import asyncio
import os

from uuid import uuid4
from urllib.parse import quote
from dotenv import load_dotenv

from src.communication.rabbitmq_event_bus import RabbitMQEventBus
from src.communication.message import AgentMessage


async def main():

    load_dotenv()

    username = quote(os.environ["RABBITMQ_USER"], safe="")
    password = quote(os.environ["RABBITMQ_PASSWORD"], safe="")
    host = os.getenv("RABBITMQ_HOST", "localhost")
    port = os.getenv("RABBITMQ_PORT", "5672")

    connection_url = (
        f"amqp://{username}:{password}@{host}:{port}/"
    )

    event_bus = RabbitMQEventBus(connection_url)

    correlation_id = uuid4()
    message_received = asyncio.Event()

    async def extraction_handler(message: AgentMessage):

        print("Extraction Agent received an event")
        print(f"Event type: {message.event_type}")
        print(f"Sender: {message.sender}")
        print(f"Payload: {message.payload}")

        if message.correlation_id == correlation_id:
            message_received.set()

    try:
        await event_bus.connect()

        await event_bus.subscribe(
            queue_name="sip870.extraction",
            routing_key="invoice.received",
            handler=extraction_handler
        )

        message = AgentMessage(
            correlation_id=correlation_id,
            event_type="invoice.received",
            sender="reception_agent",
            payload={
                "invoice_id": "INV-001",
                "file_name": "invoice.pdf",
                "file_path": "uploads/invoice.pdf"
            }
        )

        await event_bus.publish(message)

        await asyncio.wait_for(
            message_received.wait(),
            timeout=10
        )

    finally:
        await event_bus.disconnect()


if __name__ == "__main__":
    asyncio.run(main())