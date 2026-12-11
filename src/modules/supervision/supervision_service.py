import logging

from src.communication.message import AgentMessage


logger = logging.getLogger(__name__)


class SupervisionService:

    def process_event(self, message: AgentMessage) -> None:

        logger.info(
            "Supervision received event from %s",
            message.sender,
            extra={
                "correlation_id": str(message.correlation_id),
                "agent": "supervision_agent",
                "event_type": message.event_type
            }
        )