"""
Safe JSON parsing helpers for persisted AppSetting values and configuration payloads.
"""

import json
from typing import Any

from app.core.logging import get_logger

logger = get_logger("json_utils")


def safe_json_loads(raw: str | None, default: Any = None, context: str = "AppSetting") -> Any:
    """Parse JSON safely, returning `default` (or `[]` when omitted) on empty or malformed input."""
    fallback = [] if default is None else default
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        logger.warning(f"Malformed JSON in {context}; using fallback: {exc}")
        return fallback
