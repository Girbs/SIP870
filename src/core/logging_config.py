import json
import logging
import os

from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):

    def format(self, record: logging.LogRecord) -> str:

        log_entry = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=timezone.utc
            ).isoformat(),

            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "thread": record.threadName,

            "correlation_id": getattr(
                record, "correlation_id", None
            ),

            "agent": getattr(
                record, "agent", None
            ),

            "event_type": getattr(
                record, "event_type", None
            )
        }

        if record.exc_info:

            log_entry["exception"] = (
                self.formatException(record.exc_info)
            )

        return json.dumps(
            log_entry,
            ensure_ascii=False
        )


def configure_logging() -> None:

    log_level = os.getenv(
        "LOG_LEVEL", "INFO"
    ).upper()

    log_format = os.getenv(
        "LOG_FORMAT", "TEXT"
    ).upper()

    handler = logging.StreamHandler()

    if log_format == "JSON":

        handler.setFormatter(JsonFormatter())

    else:

        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | "
                "%(name)s | %(message)s"
            )
        )

    root_logger = logging.getLogger()

    root_logger.setLevel(log_level)

    root_logger.handlers.clear()

    root_logger.addHandler(handler)