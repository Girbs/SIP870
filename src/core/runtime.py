import logging

from src.core.base_agent import BaseAgent
from src.communication.event_bus import EventBus

logger = logging.getLogger(__name__)


class ApplicationRuntime:

    def __init__(self, event_bus: EventBus):

        self.event_bus = event_bus
        self.agents: list[BaseAgent] = []
        self.is_running = False

    def register_agent(self, agent: BaseAgent) -> None:

        if self.is_running:
            raise RuntimeError(
                "Cannot register agents while runtime is running."
            )

        if any(
            registered.name == agent.name
            for registered in self.agents
        ):
            raise ValueError(
                f"Agent already registered: {agent.name}"
            )

        self.agents.append(agent)

        logger.info(
            "Agent registered: %s",
            agent.name
        )

    async def start(self) -> None:

        if self.is_running:
            return

        try:

            await self.event_bus.connect()

            for agent in self.agents:

                await agent.start()

                logger.info(
                    "Agent started: %s",
                    agent.name
                )

            self.is_running = True

            logger.info(
                "Application runtime started successfully"
            )

        except Exception:

            logger.exception(
                "Application runtime startup failed"
            )

            await self.stop()

            raise

    async def stop(self) -> None:

        try:

            await self.event_bus.disconnect()

        finally:

            self.is_running = False

            logger.info(
                "Application runtime stopped"
            )