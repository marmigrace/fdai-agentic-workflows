from __future__ import annotations

import time
from typing import Any

import pytest

from fdai_workflows.tools import ALLOWED_TOOLS, Limits, RawTool, ToolError, ToolRunner


def good(evidence_id: str = "ev-x-001") -> dict[str, Any]:
    return {
        "status": "success", "evidence_id": evidence_id, "source": "synthetic",
        "observed_at": "2026-12-25T10:00:00+00:00", "data": {"k": 1}, "error": None,
    }


def runner(tools: dict[str, RawTool], **limits: Any) -> ToolRunner:
    return ToolRunner(tools, Limits(**limits))


def test_allowed_tool_returns_validated_result() -> None:
    result = runner({"metrics.query": good}).call("metrics.query")
    assert result.evidence_id == "ev-x-001"


def test_allow_list_is_read_only_tools_only() -> None:
    assert ALLOWED_TOOLS == {"metrics.query", "logs.search", "deployments.list", "runbooks.get"}


@pytest.mark.parametrize("name", ["deployments.rollback", "shell.exec", "", "METRICS.QUERY"])
def test_tool_outside_allow_list_is_refused_even_if_registered(name: str) -> None:
    r = runner({name: good})
    with pytest.raises(ToolError, match="not allowed"):
        r.call(name)
    assert r.calls == 0


def invalid_outputs() -> list[dict[str, Any]]:
    missing = good()
    del missing["error"]
    return [
        missing,
        {**good(), "extra": "field"},
        {**good(), "status": "maybe"},
        {**good(), "evidence_id": "../etc/passwd"},
        {**good(), "observed_at": "not a date"},
        {**good(), "data": "text"},
        {**good(), "data": {"blob": "x" * 5000}},
    ]


@pytest.mark.parametrize("raw", invalid_outputs())
def test_invalid_output_fails_closed(raw: dict[str, Any]) -> None:
    with pytest.raises(ToolError, match="invalid tool output"):
        runner({"logs.search": lambda: raw}).call("logs.search")


def test_reported_failure_fails_closed() -> None:
    raw = {**good(), "status": "failure", "error": {"code": "boom"}}
    with pytest.raises(ToolError, match="reported failure"):
        runner({"logs.search": lambda: raw}).call("logs.search")


def test_crashing_tool_fails_closed() -> None:
    def crash() -> dict[str, Any]:
        raise RuntimeError("secret detail")

    with pytest.raises(ToolError) as info:
        runner({"logs.search": crash}).call("logs.search")
    assert "secret detail" not in str(info.value)


def test_timeout_is_retried_once_then_fails() -> None:
    def slow() -> dict[str, Any]:
        time.sleep(0.3)
        return good()

    r = runner({"logs.search": slow}, tool_timeout_seconds=0.05, max_tool_retries=1)
    with pytest.raises(ToolError, match="timed out"):
        r.call("logs.search")
    assert r.calls == 2


def test_call_budget_is_enforced() -> None:
    r = runner({"logs.search": good}, max_tool_calls=2)
    r.call("logs.search")
    r.call("logs.search")
    with pytest.raises(ToolError, match="budget"):
        r.call("logs.search")
