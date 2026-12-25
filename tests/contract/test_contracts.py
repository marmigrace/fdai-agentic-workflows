"""The code mirrors the published contract. Contracts are read-only here."""

from __future__ import annotations

import json
from pathlib import Path

from fdai_workflows.models import ToolResult

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "contracts" / "tool-result.schema.json").read_text()
)


def test_tool_result_fields_match_published_schema() -> None:
    assert set(ToolResult.model_fields) == set(SCHEMA["properties"])
    assert set(ToolResult.model_fields) == set(SCHEMA["required"])


def test_status_values_match_published_schema() -> None:
    for status in SCHEMA["properties"]["status"]["enum"]:
        ToolResult.model_validate({
            "status": status, "evidence_id": "ev-a-1", "source": "s",
            "observed_at": "2026-12-25T10:00:00Z", "data": {}, "error": None,
        })
