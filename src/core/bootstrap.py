import os

from src.core.config import get_rabbitmq_url
from src.core.runtime import ApplicationRuntime

from src.communication.rabbitmq_event_bus import RabbitMQEventBus

from src.infrastructure.storage.local_storage import LocalStorage
from src.infrastructure.ai.invoice_model import InvoiceModel
from src.infrastructure.ai.openai_client import OpenAIClient
from src.infrastructure.salesforce.salesforce_gateway import SalesforceGateway

from src.modules.reception.reception_service import ReceptionService
from src.modules.reception.reception_agent import ReceptionAgent

from src.modules.extraction.extraction_service import ExtractionService
from src.modules.extraction.extraction_agent import ExtractionAgent

from src.modules.validation.validation_service import ValidationService
from src.modules.validation.validation_agent import ValidationAgent

from src.modules.correction.correction_service import CorrectionService
from src.modules.correction.correction_agent import CorrectionAgent

from src.modules.supervision.supervision_service import SupervisionService
from src.modules.supervision.supervision_agent import SupervisionAgent

from src.modules.integration.integration_service import IntegrationService
from src.modules.integration.integration_agent import IntegrationAgent


def create_application():

    # Communication infrastructure
    event_bus = RabbitMQEventBus(
        connection_url=get_rabbitmq_url()
    )

    # Shared infrastructure
    storage = LocalStorage()
    invoice_model = InvoiceModel()
    salesforce_gateway = SalesforceGateway()

    # AI clients
    validation_client = OpenAIClient(
        model=os.getenv("VALIDATION_MODEL")
    )

    correction_client = OpenAIClient(
        model=os.getenv("CORRECTION_MODEL")
    )

    # Reception module
    reception_service = ReceptionService()

    reception_agent = ReceptionAgent(
        event_bus=event_bus,
        reception_service=reception_service,
        storage=storage
    )

    # Extraction module
    extraction_service = ExtractionService(
        invoice_model=invoice_model,
        storage=storage
    )

    extraction_agent = ExtractionAgent(
        event_bus=event_bus,
        extraction_service=extraction_service
    )

    # Validation module
    validation_service = ValidationService(
        openai_client=validation_client
    )

    validation_agent = ValidationAgent(
        event_bus=event_bus,
        validation_service=validation_service,
        extraction_service=extraction_service,
        storage=storage
    )

    # Correction module
    correction_service = CorrectionService(
        openai_client=correction_client
    )

    correction_agent = CorrectionAgent(
        event_bus=event_bus,
        correction_service=correction_service,
        extraction_service=extraction_service,
        storage=storage
    )

    # Supervision module
    supervision_service = SupervisionService()

    supervision_agent = SupervisionAgent(
        event_bus=event_bus,
        supervision_service=supervision_service
    )

    # Integration module
    integration_service = IntegrationService(
        salesforce_gateway=salesforce_gateway
    )

    integration_agent = IntegrationAgent(
        event_bus=event_bus,
        integration_service=integration_service
    )

    # Application runtime
    runtime = ApplicationRuntime(
        event_bus=event_bus
    )

    runtime.register_agent(supervision_agent)
    runtime.register_agent(integration_agent)
    runtime.register_agent(correction_agent)
    runtime.register_agent(validation_agent)
    runtime.register_agent(extraction_agent)
    runtime.register_agent(reception_agent)

    return runtime, reception_agent, supervision_service
