import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "time": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status", "elapsed_ms", "command"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            # Do not emit exception details containing payloads or URLs.
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload)


def configure_logging(level="INFO"):
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("httpx", "httpcore", "discord.http", "sqlalchemy.engine"):
        logging.getLogger(name).setLevel(logging.WARNING)
