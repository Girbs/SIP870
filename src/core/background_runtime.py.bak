import asyncio
import logging
import threading

from concurrent.futures import Future

from src.core.bootstrap import create_application


logger = logging.getLogger(__name__)


class BackgroundRuntime:

    def __init__(self):

        self.loop = asyncio.new_event_loop()

        self.runtime = None
        self.reception_agent = None

        self.startup_future = Future()

        self.thread = threading.Thread(
            target=self._run,
            name="sip870-runtime",
            daemon=True
        )

    def _run(self):

        asyncio.set_event_loop(self.loop)

        try:

            (
                self.runtime,
                self.reception_agent,
                self.supervision_service
            ) = create_application()

            self.loop.run_until_complete(
                self.runtime.start()
            )

            self.startup_future.set_result(True)

            logger.info("Background runtime started")

            self.loop.run_forever()

        except Exception as error:

            if not self.startup_future.done():
                self.startup_future.set_exception(error)

            logger.exception("Background runtime failed")

        finally:

            if self.runtime and self.runtime.is_running:

                self.loop.run_until_complete(
                    self.runtime.stop()
                )

            self.loop.close()

            logger.info("Background runtime stopped")

    def start(self):

        self.thread.start()

        self.startup_future.result(timeout=30)

    def submit_invoice(
        self,
        file_name: str,
        file_content: bytes
    ) -> Future:

        if not self.loop.is_running():
            raise RuntimeError(
                "Background runtime is not running."
            )

        return asyncio.run_coroutine_threadsafe(
            self.reception_agent.receive_invoice(
                file_name=file_name,
                file_content=file_content
            ),
            self.loop
        )

    def stop(self):

        if self.loop.is_running():

            self.loop.call_soon_threadsafe(
                self.loop.stop
            )

        self.thread.join(timeout=10)

    def get_execution(self, correlation_id: str):
        return self.supervision_service.get_execution(
            correlation_id
        )