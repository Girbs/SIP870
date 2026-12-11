import logging

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage
from src.modules.supervision.supervision_service import SupervisionService


logger = logging.getLogger(__name__)


class SupervisionAgent(BaseAgent):

    def __init__(
        self,
        event_bus: EventBus,
        supervision_service: SupervisionService
    ):
        super().__init__(
            name="supervision_agent",
            event_bus=event_bus
        )

        self.supervision_service = supervision_service

    async def start(self) -> None:

        await self.subscribe(
            queue_name="sip870.supervision",
            routing_key="#"
        )

        logger.info(
            "Supervision Agent started",
            extra={"agent": self.name}
        )

    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:

        self.supervision_service.process_event(message)
