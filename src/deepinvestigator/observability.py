"""Small allow-listed JSON event logger with request correlation."""

import json
import logging
import os
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
mission_id: ContextVar[str | None] = ContextVar("mission_id", default=None)
_FIELDS = frozenset(
    {
        "method",
        "route",
        "status_code",
        "duration_ms",
        "status",
        "provider",
        "model_id",
        "steps_used",
        "tool_calls",
        "retry_count",
        "token_usage",
        "evidence_count",
        "findings_count",
        "error_type",
        "tool_name",
        "storage_backend",
        "chunk_count",
        "requested_top_k",
        "retrieved_count",
        "strategy",
        "request_duration_ms",
        "inference_duration_ms",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "stop_reason",
        "attempt",
        "findings_checked",
        "findings_retained",
        "findings_removed",
        "verifier_id",
        "accepted_count",
        "rejected_count",
        "abstained_count",
        "supported_count",
        "contradicted_count",
        "insufficient_count",
        "error_count",
        "unavailable_count",
        "persistence_status",
    }
)
_logger = logging.getLogger("deepinvestigator.events")
_CATEGORIES = {
    "provider": {
        "mock",
        "bedrock",
        "ollama",
        "MockLLMProvider",
        "BedrockProvider",
        "OllamaProvider",
        "unknown",
        "other",
    },
    "model_id": {"mock-model", "openai.gpt-oss-120b-1:0"},
    "verifier_id": {"conservative-rules-v1", "guarded-minilm-nli-fp32-v2", "minilm-nli-fp32-v1"},
    "tool_name": {"echo_objective", "analyze_image"},
    "stop_reason": {
        "end_turn",
        "tool_use",
        "max_tokens",
        "stop_sequence",
        "guardrail_intervened",
        "content_filtered",
        "malformed_model_output",
        "malformed_tool_use",
        "model_context_window_exceeded",
    },
    "error_type": {
        "unhandled_exception",
        "mission_error",
        "tool_error",
        "provider_error",
        "ingestion_error",
        "storage_error",
        "retrieval_error",
        "checkpoint_error",
    },
    "storage_backend": {"upload", "LocalDocumentStorage", "S3DocumentStorage"},
    "strategy": {"hashing-dense-v1", "minilm-l6-v2"},
    "status": {
        "success",
        "failure",
        "completed",
        "failed",
        "cancelled",
        "budget_exhausted",
        "running",
        "interrupted",
        "pending",
    },
    "method": {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"},
    "persistence_status": {"success", "failure"},
}


class _UvicornExceptionFilter(logging.Filter):
    """Prevent server tracebacks from exposing untrusted exception messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            record.msg = "Unhandled ASGI exception (details redacted)"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return True


def configure_logging() -> None:
    """Configure only our logger and suppress Uvicorn's raw access lines."""
    _logger.handlers.clear()
    _logger.addHandler(logging.StreamHandler(sys.stdout))
    _logger.propagate = False
    _logger.setLevel(
        getattr(logging, os.getenv("DEEPINVESTIGATOR_LOG_LEVEL", "INFO").upper(), logging.INFO)
    )
    logging.getLogger("uvicorn.access").disabled = True
    error_logger = logging.getLogger("uvicorn.error")
    if not any(isinstance(item, _UvicornExceptionFilter) for item in error_logger.filters):
        error_logger.addFilter(_UvicornExceptionFilter())


def safe_request_id(value: str | None) -> str:
    return value if value and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) else uuid4().hex


def emit(event: str, **fields: Any) -> None:
    try:
        data: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": "INFO",
            "event": event,
            "service": "deepinvestigator",
            "environment": os.getenv("DEEPINVESTIGATOR_ENVIRONMENT", "local"),
            "request_id": request_id.get(),
            "mission_id": mission_id.get(),
        }
        data.update(
            {
                k: (v if v in _CATEGORIES[k] else "other")
                if k in _CATEGORIES and isinstance(v, str)
                else v
                for k, v in fields.items()
                if k in _FIELDS and isinstance(v, (str, int, float, bool, type(None)))
            }
        )
        _logger.info(json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
    except Exception:
        pass  # Observability must not change application behavior.
