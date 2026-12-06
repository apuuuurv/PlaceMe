"""Structured logging configuration with request correlation."""

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime

request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


def log_event(name: str, **fields: str | int | bool | None) -> dict[str, object]:
    """``extra=`` payload for a structured log event (never pass secrets or bodies)."""
    return {"event": name, "event_data": fields}


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON for container and CI logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        req_id = request_id_ctx.get()
        if req_id is not None:
            payload["request_id"] = req_id
        # Structured security events: logger.warning(msg, extra=log_event(name, **fields)).
        event = getattr(record, "event", None)
        if event is not None:
            payload["event"] = event
            payload["data"] = getattr(record, "event_data", {})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root and uvicorn loggers with JSON output."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lib_logger = logging.getLogger(logger_name)
        lib_logger.handlers.clear()
        lib_logger.addHandler(handler)
        lib_logger.setLevel(level)
        lib_logger.propagate = False
