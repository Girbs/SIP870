import logging
import os

from uuid import uuid4
from dotenv import load_dotenv

from src.core.logging_config import configure_logging


load_dotenv()


def main():

    configure_logging()

    logger = logging.getLogger("sip870.test")

    correlation_id = str(uuid4())

    logger.info("Application started successfully")

    logger.info(
        "Invoice received successfully",
        extra={
            "correlation_id": correlation_id,
            "agent": "reception_agent",
            "event_type": "invoice.received"
        }
    )

    logger.warning(
        "Invoice rejected",
        extra={
            "correlation_id": correlation_id,
            "agent": "reception_agent",
            "event_type": "invoice.rejected"
        }
    )

    try:

        raise ValueError("Simulated processing error")

    except ValueError:

        logger.exception(
            "Invoice processing failed",
            extra={
                "correlation_id": correlation_id,
                "agent": "reception_agent",
                "event_type": "reception.failed"
            }
        )

    logger.debug("Debug message")


if __name__ == "__main__":
    main()
    