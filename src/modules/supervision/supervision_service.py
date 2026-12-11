import logging
from copy import deepcopy
from threading import Lock

from src.communication.message import AgentMessage

logger = logging.getLogger(__name__)


class SupervisionService:

    def __init__(self):
        self._executions = {}
        self._lock = Lock()

    def process_event(self, message: AgentMessage) -> None:

        correlation_id = str(message.correlation_id)

        event = {
            "event_id": str(message.event_id),
            "event_type": message.event_type,
            "sender": message.sender,
            "timestamp": message.timestamp.isoformat(),
            "payload": deepcopy(message.payload),
        }

        with self._lock:

            if correlation_id not in self._executions:
                self._executions[correlation_id] = {
                    "correlation_id": correlation_id,
                    "events": [],
                    "latest_event": None,
                }

            execution = self._executions[correlation_id]

            if any(
                existing["event_id"] == event["event_id"]
                for existing in execution["events"]
            ):
                return

            execution["events"].append(event)
            execution["latest_event"] = event

        logger.info(
            "Supervision received event from %s",
            message.sender,
            extra={
                "correlation_id": correlation_id,
                "agent": "supervision_agent",
                "event_type": message.event_type,
            },
        )

    def get_execution(self, correlation_id: str):

        with self._lock:
            return deepcopy(
                self._executions.get(str(correlation_id))
            )

