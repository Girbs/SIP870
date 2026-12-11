import logging
from typing import Any
from uuid import UUID, uuid4

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage
from src.modules.reception.reception_service import (
    ReceptionService,
    DocumentValidationError
)
from src.infrastructure.storage.local_storage import LocalStorage


logger = logging.getLogger(__name__)


class ReceptionAgent(BaseAgent):

    def __init__(
        self,
        event_bus: EventBus,
        reception_service: ReceptionService,
        storage: LocalStorage
    ):
        super().__init__(
            name="reception_agent",
            event_bus=event_bus
        )

        self.reception_service = reception_service
        self.storage = storage

    async def start(self) -> None:

        logger.info(
            "Reception Agent started",
            extra={"agent": self.name}
        )

    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:

        raise NotImplementedError(
            "Reception Agent does not consume events."
        )

    async def publish_outcome(
        self,
        event_type: str,
        correlation_id: UUID,
        payload: dict[str, Any]
    ) -> str | None:

        try:

            await self.publish(
                event_type=event_type,
                correlation_id=correlation_id,
                payload=payload
            )

            return event_type

        except Exception:

            logger.exception(
                "Unable to publish reception outcome",
                extra={
                    "correlation_id": str(correlation_id),
                    "agent": self.name,
                    "event_type": event_type
                }
            )

            return None

    async def receive_invoice(
        self,
        file_name: str,
        file_content: bytes
    ) -> dict:

        correlation_id = uuid4()

        log_context = {
            "correlation_id": str(correlation_id),
            "agent": self.name
        }

        logger.info(
            "Invoice reception started",
            extra=log_context
        )

        try:

            # 1. Technical validation

            self.reception_service.validate_document(
                file_name,
                file_content
            )

            logger.info(
                "Document technical validation passed",
                extra=log_context
            )

            # 2. Generate document fingerprint

            file_hash = self.reception_service.calculate_hash(
                file_content
            )

            logger.info(
                "Document fingerprint generated",
                extra=log_context
            )

            # 3. Duplicate verification

            is_duplicate = await self.reception_service.check_duplicate(
                file_hash
            )

            if is_duplicate:

                raise DocumentValidationError(
                    "This invoice has already been submitted."
                )

            logger.info(
                "Mock duplicate verification passed",
                extra=log_context
            )

            # 4. Temporary storage

            storage_key = self.storage.save(
                document_id=correlation_id,
                file_name=file_name,
                file_content=file_content
            )

            logger.info(
                "Document saved to temporary storage",
                extra=log_context
            )

            # 5. Publish reception event

            await self.publish(
                event_type="invoice.received",
                correlation_id=correlation_id,
                payload={
                    "file_name": file_name,
                    "file_hash": file_hash,
                    "storage_key": storage_key
                }
            )

            logger.info(
                "Invoice reception completed successfully",
                extra={
                    **log_context,
                    "event_type": "invoice.received"
                }
            )

            return {
                "status": "accepted",
                "correlation_id": str(correlation_id),
                "file_name": file_name,
                "file_hash": file_hash,
                "storage_key": storage_key,
                "duplicate_check": "mock_passed",
                "event_published": "invoice.received",
                "message": "Document accepted successfully."
            }

        except DocumentValidationError as error:

            logger.warning(
                "Document rejected: %s",
                str(error),
                extra={
                    **log_context,
                    "event_type": "invoice.rejected"
                }
            )

            event_published = await self.publish_outcome(
                event_type="invoice.rejected",
                correlation_id=correlation_id,
                payload={
                    "file_name": file_name,
                    "reason_code": "DOCUMENT_REJECTED",
                    "reason": str(error),
                    "retryable": False
                }
            )

            return {
                "status": "rejected",
                "correlation_id": str(correlation_id),
                "file_name": file_name,
                "event_published": event_published,
                "message": str(error)
            }

        except Exception:

            logger.exception(
                "Invoice reception failed",
                extra={
                    **log_context,
                    "event_type": "reception.failed"
                }
            )

            event_published = await self.publish_outcome(
                event_type="reception.failed",
                correlation_id=correlation_id,
                payload={
                    "file_name": file_name,
                    "reason_code": "RECEPTION_ERROR",
                    "reason": "An unexpected reception error occurred.",
                    "retryable": False
                }
            )

            return {
                "status": "failed",
                "correlation_id": str(correlation_id),
                "file_name": file_name,
                "event_published": event_published,
                "message": "An unexpected reception error occurred."
            }