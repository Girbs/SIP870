import aio_pika

from src.communication.event_bus import (
    EventBus,
    MessageHandler
)
from src.communication.message import AgentMessage


class RabbitMQEventBus(EventBus):

    def __init__(
        self,
        connection_url: str,
        exchange_name: str = "sip870.events"
    ):
        self.connection_url = connection_url
        self.exchange_name = exchange_name

        self.connection = None
        self.channel = None
        self.exchange = None

    async def connect(self) -> None:

        self.connection = await aio_pika.connect_robust(
            self.connection_url
        )

        self.channel = await self.connection.channel()

        self.exchange = await self.channel.declare_exchange(
            self.exchange_name,
            aio_pika.ExchangeType.TOPIC,
            durable=True
        )

        print("Connected to RabbitMQ successfully")

    async def publish(self, message: AgentMessage) -> None:

        if self.exchange is None:
            raise RuntimeError("EventBus is not connected")

        rabbitmq_message = aio_pika.Message(
            body=message.model_dump_json().encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=str(message.event_id),
            correlation_id=str(message.correlation_id),
            type=message.event_type,
            timestamp=message.timestamp
        )

        await self.exchange.publish(
            rabbitmq_message,
            routing_key=message.event_type
        )

        print(f"Event published: {message.event_type}")

    async def subscribe(
        self,
        queue_name: str,
        routing_key: str,
        handler: MessageHandler
    ) -> None:

        if self.channel is None or self.exchange is None:
            raise RuntimeError("EventBus is not connected")

        queue = await self.channel.declare_queue(
            queue_name,
            durable=True
        )

        await queue.bind(
            self.exchange,
            routing_key=routing_key
        )

        async def on_message(
            incoming_message: aio_pika.IncomingMessage
        ) -> None:

            async with incoming_message.process(requeue=False):

                message = AgentMessage.model_validate_json(
                    incoming_message.body
                )

                await handler(message)

        await queue.consume(on_message)

        print(f"Subscribed: {queue_name} -> {routing_key}")

    async def disconnect(self) -> None:

        if self.connection and not self.connection.is_closed:
            await self.connection.close()

        print("Disconnected from RabbitMQ")