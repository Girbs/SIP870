import logging

import httpx

from src.communication.message import AgentMessage
from src.infrastructure.salesforce.salesforce_gateway import (
    SalesforceGateway
)

logger = logging.getLogger(__name__)


class IntegrationService:

    APPROVAL_EVENTS = {
        "validation.passed": "ai",
        "invoice.manual_approved": "human",
        "invoice.manual_corrected": "human"
    }

    def __init__(
        self,
        salesforce_gateway: SalesforceGateway
    ):
        self.salesforce_gateway = salesforce_gateway

    def build_request(
        self,
        message: AgentMessage
    ) -> dict:

        if message.event_type not in self.APPROVAL_EVENTS:
            raise ValueError(
                "Invoice has not been approved for integration."
            )

        payload = message.payload

        invoice = payload.get("extracted_data")
        document_hash = payload.get("file_hash")

        if not isinstance(invoice, dict) or not invoice:
            raise ValueError("Invoice data is missing.")

        if not document_hash:
            raise ValueError("Document hash is missing.")

        return {
            "correlation_id": str(message.correlation_id),
            "event_id": str(message.event_id),
            "document_hash": document_hash,
            "approval_source": self.APPROVAL_EVENTS[
                message.event_type
            ],
            "correction_attempt": payload.get(
                "correction_attempt", 0
            ),
            "schema_version": message.schema_version,
            "invoice": invoice
        }

    async def integrate_invoice(
        self,
        message: AgentMessage
    ) -> dict:

        request = self.build_request(message)

        try:
            response = await self.salesforce_gateway.create_invoice(
                request
            )

        except httpx.RequestError:

            return {
                "success": False,
                "status": "UNKNOWN",
                "error_code": "COMMUNICATION_ERROR",
                "retryable": True,
                "message": (
                    "Salesforce integration outcome "
                    "could not be confirmed."
                )
            }

        try:
            result = response.json()

        except ValueError:

            return {
                "success": False,
                "status": "UNKNOWN",
                "http_status": response.status_code,
                "error_code": "INVALID_RESPONSE",
                "retryable": False,
                "message": "Invalid Salesforce response."
            }

        if (
            response.status_code in (200, 201)
            and isinstance(result, dict)
            and result.get("success") is True
            and result.get("status") in (
                "CREATED",
                "ALREADY_INTEGRATED"
            )
            and result.get("invoice_record_id")
            and result.get("correlation_id") == request["correlation_id"]
            and result.get("event_id") == request["event_id"]
        ):

            logger.info(
                "Invoice successfully integrated into Salesforce"
            )

            return {
                **result,
                "http_status": response.status_code
            }

        if isinstance(result, dict):

            return {
                **result,
                "success": False,
                "http_status": response.status_code,
                "status": result.get("status", "FAILED"),
                "retryable": result.get("retryable") is True
            }

        return {
            "success": False,
            "status": "FAILED",
            "http_status": response.status_code,
            "error_code": "SALESFORCE_API_ERROR",
            "retryable": False,
            "message": "Salesforce rejected the request."
        }
