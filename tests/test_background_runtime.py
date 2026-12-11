import logging
import time

from src.core.background_runtime import BackgroundRuntime


from src.core.logging_config import configure_logging

configure_logging()


def main():

    background_runtime = BackgroundRuntime()

    try:

        background_runtime.start()

        print("Background runtime started successfully")

        print(
            "Background thread active:",
            background_runtime.thread.is_alive()
        )

        print(
            "Event loop running:",
            background_runtime.loop.is_running()
        )

        future = background_runtime.submit_invoice(
            file_name="invalid_invoice.txt",
            file_content=b"Test invoice content"
        )

        result = future.result(timeout=30)

        print("Reception result:", result)

        assert result["status"] == "rejected"
        assert result["event_published"] == "invoice.rejected"

        time.sleep(2)

    finally:

        background_runtime.stop()

        print(
            "Background thread active:",
            background_runtime.thread.is_alive()
        )

        assert not background_runtime.thread.is_alive()

        print("Background runtime stopped successfully")


if __name__ == "__main__":
    main()