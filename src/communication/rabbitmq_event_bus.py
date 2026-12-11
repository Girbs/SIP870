import logging

import aio_pika

from src.communication.event_bus import EventBus, MessageHandler
from src.communication.message import AgentMessage


logger = logging.getLogger(__name__)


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

        logger.info(
            "Connected to RabbitMQ successfully"
        )


    async def publish(self, message: AgentMessage) -> None:

        if self.exchange is None:

            raise RuntimeError("EventBus is not connected")

        log_context = {
            "correlation_id": str(message.correlation_id),
            "agent": message.sender,
            "event_type": message.event_type
        }

        rabbitmq_message = aio_pika.Message(
            body=message.model_dump_json().encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=str(message.event_id),
            correlation_id=str(message.correlation_id),
            type=message.event_type,
            timestamp=message.timestamp
        )

        try:

            await self.exchange.publish(
                rabbitmq_message,
                routing_key=message.event_type
            )

            logger.info(
                "Event published successfully",
                extra=log_context
            )

        except Exception:

            logger.exception(
                "Event publication failed",
                extra=log_context
            )

            raise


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

            log_context = {
                "correlation_id": incoming_message.correlation_id,
                "event_type": incoming_message.type
            }

            try:

                async with incoming_message.process(requeue=False):

                    message = AgentMessage.model_validate_json(
                        incoming_message.body
                    )

                    log_context = {
                        "correlation_id": str(message.correlation_id),
                        "agent": message.sender,
                        "event_type": message.event_type
                    }

                    logger.info(
                        "Event received from queue %s",
                        queue_name,
                        extra=log_context
                    )

                    await handler(message)

                logger.info(
                    "Event processed and acknowledged: %s",
                    queue_name,
                    extra=log_context
                )

            except Exception:

                logger.exception(
                    "Event processing failed: %s",
                    queue_name,
                    extra=log_context
                )

                raise

        await queue.consume(on_message)

        logger.info(
            "Subscribed: %s -> %s",
            queue_name,
            routing_key
        )


    async def disconnect(self) -> None:

        if self.connection and not self.connection.is_closed:

            await self.connection.close()

        logger.info("Disconnected from RabbitMQ")