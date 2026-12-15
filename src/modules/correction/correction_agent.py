import asyncio
import logging
import time

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage

from src.infrastructure.storage.local_storage import LocalStorage

from src.modules.extraction.extraction_service import ExtractionService
from src.modules.correction.correction_service import CorrectionService
from src.modules.validation.escalation import build_escalation_payload

logger = logging.getLogger(__name__)


class CorrectionAgent(BaseAgent):

    def __init__(
        self,
        event_bus: EventBus,
        correction_service: CorrectionService,
        extraction_service: ExtractionService,
        storage: LocalStorage
    ):
        super().__init__(
            name="correction_agent",
            event_bus=event_bus
        )

        self.correction_service = correction_service
        self.extraction_service = extraction_service
        self.storage = storage

    async def start(self) -> None:

        await self.subscribe(
            queue_name="sip870.correction",
            routing_key="validation.failed"
        )

        logger.info("Correction Agent started")

    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:

        correlation_id = message.correlation_id

        log_context = {
            "correlation_id": str(correlation_id),
            "agent": self.name
        }

        start_time = time.perf_counter()

        logger.info(
            "Invoice correction started",
            extra=log_context
        )

        try:

            storage_key = message.payload["storage_key"]

            extracted_data = message.payload["extracted_data"]

            validation_report = message.payload["validation_report"]

            correction_attempt = (
                message.payload.get("correction_attempt", 0) + 1
            )

            file_content = await asyncio.to_thread(
                self.storage.read,
                storage_key
            )

            image = await asyncio.to_thread(
                self.extraction_service.prepare_image,
                storage_key,
                file_content
            )

            corrected_data = (
                await self.correction_service.correct_invoice(
                    image=image,
                    extracted_data=extracted_data,
                    validation_report=validation_report
                )
            )

        except Exception as error:

            logger.exception(
                "Invoice correction failed",
                extra=log_context
            )

            # A failed automatic correction must not end the process:
            # hand the invoice over to a human reviewer, together with
            # the validation findings that could not be fixed.
            escalation_payload = build_escalation_payload(
                payload=message.payload,
                stage="correction",
                reason_code="CORRECTION_ERROR",
                reason=(
                    "Automatic correction could not be completed. "
                    "Please review and correct the invoice manually."
                ),
                error=error
            )

            if escalation_payload is not None:

                await self.publish(
                    event_type="validation.escalated",
                    correlation_id=correlation_id,
                    payload=escalation_payload
                )

                logger.warning(
                    "Invoice escalated to manual review "
                    "after a correction error",
                    extra={
                        **log_context,
                        "event_type": "validation.escalated"
                    }
                )

                return

            # No invoice data is available for a reviewer.
            await self.publish(
                event_type="correction.failed",
                correlation_id=correlation_id,
                payload={
                    **message.payload,
                    "reason_code": "CORRECTION_ERROR",
                    "reason": "Unable to correct invoice data.",
                    "retryable": False
                }
            )

            return

        duration = round(
            time.perf_counter() - start_time,
            3
        )

        payload = {
            **message.payload,
            "extracted_data": corrected_data,
            "correction_attempt": correction_attempt,
            "correction_duration_seconds": duration,
            "correction_changed": corrected_data != extracted_data
        }

        # Remove the outdated validation result.
        payload.pop("validation_report", None)
        payload.pop("validation_duration_seconds", None)
        payload.pop("validation_error_type", None)

        await self.publish(
            event_type="invoice.corrected",
            correlation_id=correlation_id,
            payload=payload
        )

        logger.info(
            "Invoice correction completed | Attempt: %s | Duration: %.3f seconds",
            correction_attempt,
            duration,
            extra={
                **log_context,
                "event_type": "invoice.corrected"
            }
        )
