"""Structured logging configuration with request-ID correlation and secret redaction."""

from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("billcraft_request_id", default="-")

_REDACT_PATTERNS = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(postgresql(?:\+\w+)?://[^:]+:)[^@]+(@)", re.IGNORECASE), r"\1[REDACTED]\2"),
    (re.compile(r"(apikey\s*[:=]\s*)[A-Za-z0-9._-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"\b(sb_secret_|sbp_)[A-Za-z0-9._-]+\b"), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
)


def redact_sensitive_text(message: str) -> str:
    out = str(message)
    for pattern, repl in _REDACT_PATTERNS:
        out = pattern.sub(repl, out)
    return out


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get("-")
        return True


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "requestId": getattr(record, "request_id", "-"),
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO", log_format: str = "text") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, (level or "INFO").upper(), logging.INFO))

    req_filter = RequestIdFilter()
    formatter: logging.Formatter
    if log_format == "json":
        formatter = JsonLogFormatter()
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s")

    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.addFilter(req_filter)
        root.addHandler(handler)
    else:
        for h in root.handlers:
            h.setFormatter(formatter)
            if not any(isinstance(f, RequestIdFilter) for f in h.filters):
                h.addFilter(req_filter)
