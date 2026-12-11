import logging
import time

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage

from src.modules.extraction.extraction_service import (
    ExtractionService
)


logger = logging.getLogger(__name__)


class ExtractionAgent(BaseAgent):

    def __init__(
        self,
        event_bus: EventBus,
        extraction_service: ExtractionService
    ):

        super().__init__(
            name="extraction_agent",
            event_bus=event_bus
        )

        self.extraction_service = extraction_service

    async def start(self) -> None:

        await self.subscribe(
            queue_name="sip870.extraction",
            routing_key="invoice.received"
        )

        logger.info("Extraction Agent started")

    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:

        correlation_id = message.correlation_id

        log_context = {
            "correlation_id": str(correlation_id),
            "agent": self.name
        }

        logger.info(
            "Invoice extraction started",
            extra=log_context
        )

        start_time = time.perf_counter()

        try:

            storage_key = message.payload["storage_key"]

            extracted_data = (
                await self.extraction_service.extract_invoice(
                    storage_key
                )
            )

        except Exception:

            logger.exception(
                "Invoice extraction failed",
                extra=log_context
            )

            await self.publish(
                event_type="extraction.failed",
                correlation_id=correlation_id,
                payload={
                    **message.payload,
                    "reason_code": "EXTRACTION_ERROR",
                    "reason": "Unable to extract invoice data.",
                    "retryable": False
                }
            )

            return

        duration = round(
            time.perf_counter() - start_time,
            3
        )

        await self.publish(
            event_type="invoice.extracted",
            correlation_id=correlation_id,
            payload={
                **message.payload,
                "extracted_data": extracted_data,
                "model_version": "1.0.0",
                "extraction_duration_seconds": duration,
                "correction_attempt": 0
            }
        )

        logger.info(
            "Invoice extraction completed in %.3f seconds",
            duration,
            extra={
                **log_context,
                "event_type": "invoice.extracted"
            }
        )