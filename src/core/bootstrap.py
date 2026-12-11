from src.core.config import get_rabbitmq_url
from src.core.runtime import ApplicationRuntime

from src.communication.rabbitmq_event_bus import RabbitMQEventBus

from src.infrastructure.storage.local_storage import LocalStorage
from src.infrastructure.ai.invoice_model import InvoiceModel
from src.infrastructure.ai.openai_client import OpenAIClient

from src.modules.reception.reception_agent import ReceptionAgent
from src.modules.reception.reception_service import ReceptionService

from src.modules.extraction.extraction_agent import ExtractionAgent
from src.modules.extraction.extraction_service import ExtractionService

from src.modules.validation.validation_agent import ValidationAgent
from src.modules.validation.validation_service import ValidationService

from src.modules.supervision.supervision_agent import SupervisionAgent
from src.modules.supervision.supervision_service import SupervisionService


def create_application() -> tuple[ApplicationRuntime, ReceptionAgent]:

    # Shared infrastructure

    event_bus = RabbitMQEventBus(
        connection_url=get_rabbitmq_url()
    )

    storage = LocalStorage()

    invoice_model = InvoiceModel()

    openai_client = OpenAIClient()

    # Reception Module

    reception_service = ReceptionService(
        max_file_size_mb=10,
        max_pdf_pages=1
    )

    reception_agent = ReceptionAgent(
        event_bus=event_bus,
        reception_service=reception_service,
        storage=storage
    )

    # Extraction Module

    extraction_service = ExtractionService(
        invoice_model=invoice_model,
        storage=storage
    )

    extraction_agent = ExtractionAgent(
        event_bus=event_bus,
        extraction_service=extraction_service
    )

    # Validation Module

    validation_service = ValidationService(
        openai_client=openai_client
    )

    validation_agent = ValidationAgent(
        event_bus=event_bus,
        validation_service=validation_service,
        extraction_service=extraction_service,
        storage=storage
    )

    # Supervision Module

    supervision_service = SupervisionService()

    supervision_agent = SupervisionAgent(
        event_bus=event_bus,
        supervision_service=supervision_service
    )

    # Application Runtime

    runtime = ApplicationRuntime(
        event_bus=event_bus
    )

    runtime.register_agent(supervision_agent)
    runtime.register_agent(validation_agent)
    runtime.register_agent(extraction_agent)
    runtime.register_agent(reception_agent)

    return runtime, reception_agent, supervision_service
