import os
from urllib.parse import quote

from dotenv import load_dotenv

load_dotenv()


def get_rabbitmq_url() -> str:

    username = quote(
        os.environ["RABBITMQ_USER"],
        safe=""
    )

    password = quote(
        os.environ["RABBITMQ_PASSWORD"],
        safe=""
    )

    host = os.getenv(
        "RABBITMQ_HOST",
        "localhost"
    )

    port = os.getenv(
        "RABBITMQ_PORT",
        "5672"
    )

    return (
        f"amqp://{username}:{password}"
        f"@{host}:{port}/"
    )