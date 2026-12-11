from src.core.config import get_rabbitmq_url
from src.core.runtime import ApplicationRuntime

from src.communication.rabbitmq_event_bus import RabbitMQEventBus
from src.infrastructure.storage.local_storage import LocalStorage

from src.modules.reception.reception_agent import ReceptionAgent
from src.modules.reception.reception_service import ReceptionService

from src.modules.supervision.supervision_agent import SupervisionAgent
from src.modules.supervision.supervision_service import SupervisionService


def create_application() -> tuple[ApplicationRuntime, ReceptionAgent]:

    # Communication infrastructure
    event_bus = RabbitMQEventBus(
        connection_url=get_rabbitmq_url()
    )

    # Shared infrastructure
    storage = LocalStorage()

    # Business services
    reception_service = ReceptionService(
        max_file_size_mb=10,
        max_pdf_pages=1
    )

    supervision_service = SupervisionService()

    # Agents
    reception_agent = ReceptionAgent(
        event_bus=event_bus,
        reception_service=reception_service,
        storage=storage
    )

    supervision_agent = SupervisionAgent(
        event_bus=event_bus,
        supervision_service=supervision_service
    )

    # Application runtime
    runtime = ApplicationRuntime(
        event_bus=event_bus
    )

    # Register agents
    runtime.register_agent(reception_agent)
    runtime.register_agent(supervision_agent)

    return runtime, reception_agent