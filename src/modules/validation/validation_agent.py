import asyncio
import logging
import time

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage

from src.infrastructure.storage.local_storage import LocalStorage

from src.modules.extraction.extraction_service import (
    ExtractionService
)

from src.modules.validation.validation_service import (
    ValidationService
)

from src.modules.validation.escalation import (
    build_escalation_payload,
    build_validation_failure_payload,
    get_correction_attempt
)

logger = logging.getLogger(__name__)


class ValidationAgent(BaseAgent):

    MAX_CORRECTION_ATTEMPTS = 1

    def __init__(
        self,
        event_bus: EventBus,
        validation_service: ValidationService,
        extraction_service: ExtractionService,
        storage: LocalStorage
    ):

        super().__init__(
            name="validation_agent",
            event_bus=event_bus
        )

        self.validation_service = validation_service
        self.extraction_service = extraction_service
        self.storage = storage

    async def start(self) -> None:

        await self.subscribe(
            queue_name="sip870.validation",
            routing_key="invoice.extracted"
        )

        await self.subscribe(
            queue_name="sip870.validation.corrected",
            routing_key="invoice.corrected"
        )

    logger.info("Validation Agent started")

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
            "Invoice validation started",
            extra=log_context
        )

        try:

            storage_key = message.payload["storage_key"]

            extracted_data = message.payload["extracted_data"]

            correction_attempt = message.payload.get(
                "correction_attempt", 0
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

            report = await self.validation_service.validate_invoice(
                image=image,
                extracted_data=extracted_data,
                correction_attempt=correction_attempt
            )

        except Exception as error:

            logger.exception(
                "Invoice validation encountered a technical error",
                extra=log_context
            )

            # A technical validation error is handled like a failed
            # validation: the invoice goes to the Correction module
            # first, never straight to a human reviewer.
            failure_payload = None

            if (
                get_correction_attempt(message.payload)
                < self.MAX_CORRECTION_ATTEMPTS
            ):
                failure_payload = build_validation_failure_payload(
                    payload=message.payload,
                    reason_code="VALIDATION_ERROR",
                    reason=(
                        "Automatic validation could not be completed. "
                        "Verify every invoice field against the "
                        "original document."
                    ),
                    error=error
                )

            if failure_payload is not None:

                await self.publish(
                    event_type="validation.failed",
                    correlation_id=correlation_id,
                    payload=failure_payload
                )

                logger.warning(
                    "Invoice sent to correction "
                    "after a validation error",
                    extra={
                        **log_context,
                        "event_type": "validation.failed"
                    }
                )

                return

            # The correction has already been attempted (or is not
            # possible): hand the invoice over to a human reviewer.
            escalation_payload = build_escalation_payload(
                payload=message.payload,
                stage="validation",
                reason_code="VALIDATION_ERROR",
                reason=(
                    "Automatic validation could not be completed. "
                    "Please review the invoice manually."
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
                    "after a validation error",
                    extra={
                        **log_context,
                        "event_type": "validation.escalated"
                    }
                )

                return

            # No invoice data is available for a reviewer.
            await self.publish(
                event_type="validation.error",
                correlation_id=correlation_id,
                payload={
                    **message.payload,
                    "reason_code": "VALIDATION_ERROR",
                    "reason": "Unable to complete invoice validation.",
                    "retryable": False
                }
            )

            return

        duration = round(
            time.perf_counter() - start_time,
            3
        )

        if report.status == "passed":

            event_type = "validation.passed"

        elif correction_attempt >= self.MAX_CORRECTION_ATTEMPTS:

            event_type = "validation.escalated"

        else:

            event_type = "validation.failed"

        await self.publish(
            event_type=event_type,
            correlation_id=correlation_id,
            payload={
                **message.payload,
                "validation_report": report.model_dump(
                    mode="json"
                ),
                "validation_duration_seconds": duration
            }
        )

        logger.info(
            "Invoice validation completed: %s | Issues: %s | Duration: %.3f seconds",
            report.status,
            len(report.issues),
            duration,
            extra={
                **log_context,
                "event_type": event_type
            }
        )
