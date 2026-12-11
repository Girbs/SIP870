import logging
import time

import httpx

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage
from src.modules.integration.integration_service import (
    IntegrationService
)

logger = logging.getLogger(__name__)


class IntegrationAgent(BaseAgent):

    def __init__(
        self,
        event_bus: EventBus,
        integration_service: IntegrationService
    ):
        super().__init__(
            name="integration_agent",
            event_bus=event_bus
        )

        self.integration_service = integration_service

    async def start(self) -> None:

        await self.subscribe(
            queue_name="sip870.integration.validated",
            routing_key="validation.passed"
        )

        await self.subscribe(
            queue_name="sip870.integration.manual_approved",
            routing_key="invoice.manual_approved"
        )

        await self.subscribe(
            queue_name="sip870.integration.manual_corrected",
            routing_key="invoice.manual_corrected"
        )

        logger.info("Integration Agent started")

    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:

        if (
            message.event_type
            not in self.integration_service.APPROVAL_EVENTS
        ):
            return

        started_at = time.perf_counter()

        log_context = {
            "correlation_id": str(message.correlation_id),
            "agent": self.name,
            "event_type": message.event_type
        }

        logger.info(
            "Salesforce integration started",
            extra=log_context
        )

        await self.publish(
            event_type="integration.started",
            correlation_id=message.correlation_id,
            payload={
                **message.payload,
                "approval_event_id": str(message.event_id),
                "approval_source":
                    self.integration_service.APPROVAL_EVENTS[
                        message.event_type
                    ]
            }
        )

        try:

            result = await (
                self.integration_service.integrate_invoice(
                    message
                )
            )

        except ValueError:

            result = {
                "success": False,
                "status": "FAILED",
                "error_code": "INVALID_INTEGRATION_DATA",
                "retryable": False,
                "message": "Invalid invoice integration data."
            }

        except httpx.HTTPStatusError as error:

            result = {
                "success": False,
                "status": "FAILED",
                "error_code": "AUTHENTICATION_ERROR",
                "http_status": error.response.status_code,
                "retryable": False,
                "message": "Salesforce authentication failed."
            }

        except Exception:

            result = {
                "success": False,
                "status": "UNKNOWN",
                "error_code": "INTEGRATION_ERROR",
                "retryable": False,
                "message": (
                    "An unexpected integration error occurred."
                )
            }

        duration = round(
            time.perf_counter() - started_at,
            3
        )

        if result.get("success") is True:

            event_type = "invoice.integrated"

        elif (
            result.get("status") == "UNKNOWN"
            or result.get("status") in (
                "CREATED",
                "ALREADY_INTEGRATED"
            )
        ):

            event_type = "integration.unknown"

        else:

            event_type = "integration.failed"

        await self.publish(
            event_type=event_type,
            correlation_id=message.correlation_id,
            payload={
                **message.payload,
                "approval_event_id": str(message.event_id),
                "approval_source":
                    self.integration_service.APPROVAL_EVENTS[
                        message.event_type
                    ],
                "integration_result": result,
                "integration_duration_seconds": duration,
                "salesforce_record_id": (
                    result.get("invoice_record_id")
                    if result.get("success") is True
                    else None
                )
            }
        )

        logger.info(
            "Integration completed: %s in %.3f seconds",
            event_type,
            duration,
            extra=log_context
        )
