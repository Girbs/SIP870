import asyncio
import logging

from src.core.bootstrap import create_application
from src.core.logging_config import configure_logging


logger = logging.getLogger(__name__)


async def main():

    runtime, reception_agent, supervision_service = create_application()

    try:

        await runtime.start()

        logger.info("SIP870 application is running")
        logger.info("Waiting for incoming events...")

        await asyncio.Event().wait()

    finally:

        await runtime.stop()


if __name__ == "__main__":

    configure_logging()

    try:

        asyncio.run(main())

    except KeyboardInterrupt:

        logger.info("Application stopped by user")