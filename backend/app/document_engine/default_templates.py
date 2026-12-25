"""Canonical structured sample templates shared by organization bootstrap and templates UI."""

import json
from pathlib import Path
from typing import Any


_SAMPLE_TEMPLATES_PATH = Path(__file__).with_name("sample_templates.json")
SAMPLE_TEMPLATES: list[dict[str, Any]] = json.loads(
    _SAMPLE_TEMPLATES_PATH.read_text(encoding="utf-8")
)

# Kept as a named alias for callers that specifically need the standard GST starter.
DEFAULT_GST_INVOICE_TEMPLATE: dict[str, Any] = SAMPLE_TEMPLATES[0]
