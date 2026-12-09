from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from src.communication.message import AgentMessage


MessageHandler = Callable[[AgentMessage], Awaitable[None]]


class EventBus(ABC):

    @abstractmethod
    async def connect(self) -> None:
        pass

    @abstractmethod
    async def publish(self, message: AgentMessage) -> None:
        pass

    @abstractmethod
    async def subscribe(
        self,
        queue_name: str,
        routing_key: str,
        handler: MessageHandler
    ) -> None:
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        pass