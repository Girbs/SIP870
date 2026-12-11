from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage


class BaseAgent(ABC):

    def __init__(
        self,
        name: str,
        event_bus: EventBus
    ):
        self.name = name
        self.event_bus = event_bus

    @abstractmethod
    async def start(self) -> None:
        pass

    @abstractmethod
    async def handle_message(
        self,
        message: AgentMessage
    ) -> None:
        pass

    async def subscribe(
        self,
        queue_name: str,
        routing_key: str
    ) -> None:

        await self.event_bus.subscribe(
            queue_name=queue_name,
            routing_key=routing_key,
            handler=self.handle_message
        )

    async def publish(
        self,
        event_type: str,
        correlation_id: UUID,
        payload: dict[str, Any]
    ) -> None:

        message = AgentMessage(
            event_type=event_type,
            correlation_id=correlation_id,
            sender=self.name,
            payload=payload
        )

        await self.event_bus.publish(message)