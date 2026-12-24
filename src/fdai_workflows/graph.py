"""LangGraph workflow: collect, hypothesise, propose, wait for a human, act, verify, report.

Every safety decision is code in `store.py` and `tools.py`. The graph only routes.
The human decision is never read from the resume payload or from any tool output.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from .models import (
    ALLOWED_ACTIONS,
    ALLOWED_SCOPES,
    MODEL_FIELD_NAMES,
    Hypothesis,
    ProposedAction,
)
from .store import AgentPort, ApprovalError, Clock, Store, utc_now
from .stubs import EvalSink, MemoryEvalSink, ModelGateway, StubGateway
from .tools import Limits, RawTool, SyntheticTools, ToolError, ToolRunner

EVIDENCE_TOOLS = ("metrics.query", "logs.search", "deployments.list", "runbooks.get")
RESOLVED_P95_MS = 500


class RunState(TypedDict, total=False):
    run_id: str
    status: str
    error: str
    started_at: str
    evidence: list[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    action: dict[str, Any]
    tool_calls: int
    cost_units: int
    execution: dict[str, Any]
    verification: dict[str, Any]
    report: dict[str, Any]


@dataclass
class Deps:
    store: Store
    gateway: ModelGateway = field(default_factory=StubGateway)
    eval_sink: EvalSink = field(default_factory=MemoryEvalSink)
    limits: Limits = field(default_factory=Limits)
    clock: Clock = utc_now
    max_steps: int = 25
    max_run_seconds: int = 60
    tools: dict[str, RawTool] | None = None  # override for fault-injection tests


UNEXPECTED_FIELD = "<unexpected field>"
MAX_REPORTED_LOCATIONS = 5


def _safe_loc(loc: tuple[int | str, ...]) -> str:
    """Name only our own model fields and list positions. Any other key may be hostile."""
    if all(isinstance(p, int) or p in MODEL_FIELD_NAMES for p in loc):
        return ".".join(str(p) for p in loc)
    return UNEXPECTED_FIELD


def open_checkpointer(path: Path) -> SqliteSaver:
    return SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))


def build_graph(deps: Deps, checkpointer: SqliteSaver) -> Any:
    port = AgentPort(deps.store)
    registry = deps.tools or SyntheticTools(deps.store, deps.clock).registry()

    def guarded(node: Callable[[RunState], RunState]) -> Any:
        """Fail closed on any refusal, limit or invalid data; enforce the time bound."""

        def run(state: RunState) -> RunState:
            if state.get("status") in ("failed", "cancelled", "denied"):
                return {}
            try:
                started = datetime.fromisoformat(state["started_at"])
                if deps.clock() - started > timedelta(seconds=deps.max_run_seconds):
                    raise ToolError("run time limit exceeded")
                return node(state)
            except ValidationError as exc:
                # Field locations only: never echo input values (they may be hostile or secret).
                locs = sorted({_safe_loc(e["loc"]) for e in exc.errors(
                    include_input=False, include_context=False, include_url=False)})
                shown = ", ".join(locs[:MAX_REPORTED_LOCATIONS])
                return {"status": "failed", "error": f"ValidationError: {shown}"}
            except (ToolError, ApprovalError) as exc:  # our own messages, safe to keep
                return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
            except Exception as exc:  # anything else: class name only, text may hold secrets
                return {"status": "failed", "error": type(exc).__name__}

        return run

    def collect_evidence(state: RunState) -> RunState:
        runner = ToolRunner(registry, deps.limits, state.get("tool_calls", 0))
        evidence = [runner.call(t).model_dump(mode="json") for t in EVIDENCE_TOOLS]
        return {"evidence": evidence, "tool_calls": runner.calls}

    def hypothesise(state: RunState) -> RunState:
        response = deps.gateway.propose(state["evidence"])  # untrusted output
        cost = state.get("cost_units", 0) + response.cost_units
        if cost > deps.limits.max_cost_units:
            raise ToolError("cost limit exceeded")
        known = {e["evidence_id"] for e in state["evidence"]}
        hypotheses = [Hypothesis.model_validate(h) for h in response.hypotheses]
        if any(not set(h.evidence_ids) <= known for h in hypotheses):
            raise ToolError("hypothesis cites unknown evidence")
        action = ProposedAction.model_validate(response.action)
        if action.action not in ALLOWED_ACTIONS or action.scope not in ALLOWED_SCOPES:
            raise ToolError("proposed action not on the allow-list")
        return {
            "hypotheses": [h.model_dump() for h in hypotheses],
            "action": action.model_dump(),
            "cost_units": cost,
        }

    def request_approval(state: RunState) -> RunState:
        port.request_approval(state["run_id"], ProposedAction.model_validate(state["action"]))
        return {}

    def await_approval(state: RunState) -> RunState:
        run_id = state["run_id"]
        if port.run_status(run_id) == "cancelled":
            return {"status": "cancelled"}
        port.set_run_status(run_id, "awaiting_approval")
        interrupt({"run_id": run_id})  # the resume value is ignored on purpose
        if port.run_status(run_id) == "cancelled":
            return {"status": "cancelled"}
        # Human wait time does not count: the run time limit restarts at each resume.
        return {"started_at": deps.clock().isoformat()}

    def execute(state: RunState) -> RunState:
        result = port.execute_approved(
            state["run_id"], ProposedAction.model_validate(state["action"])
        )
        if not result.executed:
            status = "cancelled" if "cancelled" in result.reason else "denied"
            return {"status": status, "error": result.reason}
        return {"execution": {"executed": True, "reason": result.reason}}

    def verify(state: RunState) -> RunState:
        runner = ToolRunner(registry, deps.limits, state.get("tool_calls", 0))
        after = runner.call("metrics.query")
        p95 = after.data["p95_ms"]
        return {
            "tool_calls": runner.calls,
            "verification": {
                "evidence_id": after.evidence_id,
                "p95_ms": p95,
                "resolved": p95 < RESOLVED_P95_MS,
                "linked_evidence": [e["evidence_id"] for e in state["evidence"]],
            },
        }

    def finish(state: RunState) -> RunState:
        run_id = state["run_id"]
        status = state.get("status", "running")
        if port.run_status(run_id) == "cancelled":
            status = "cancelled"
        elif status not in ("failed", "denied"):
            status = "completed"
        evidence_ids = [e["evidence_id"] for e in state.get("evidence", [])]
        report = {
            "run_id": run_id,
            "status": status,
            "error": state.get("error", ""),
            "simulated": True,
            "evidence_ids": evidence_ids,
            "hypotheses": state.get("hypotheses", []),
            "action": state.get("action"),
            "execution": state.get("execution"),
            "verification": state.get("verification"),
            "tool_calls": state.get("tool_calls", 0),
        }
        port.set_run_status(run_id, status, state.get("error", ""))
        deps.eval_sink.record(run_id, {
            "status": status,
            "tool_calls": report["tool_calls"],
            "evidence_count": len(evidence_ids),
            "executed": bool(state.get("execution")),
            "resolved": bool((state.get("verification") or {}).get("resolved")),
        })
        return {"status": status, "report": report}

    def route(next_node: str) -> Callable[[RunState], str]:
        return lambda s: "finish" if s.get("status") in ("failed", "cancelled", "denied") \
            else next_node

    g = StateGraph(RunState)
    g.add_node("collect_evidence", guarded(collect_evidence))
    g.add_node("hypothesise", guarded(hypothesise))
    g.add_node("request_approval", guarded(request_approval))
    g.add_node("await_approval", await_approval)
    g.add_node("execute", guarded(execute))
    g.add_node("verify", guarded(verify))
    g.add_node("finish", finish)
    g.add_edge(START, "collect_evidence")
    for src, nxt in [
        ("collect_evidence", "hypothesise"), ("hypothesise", "request_approval"),
        ("request_approval", "await_approval"), ("await_approval", "execute"),
        ("execute", "verify"),
    ]:
        g.add_conditional_edges(src, route(nxt), [nxt, "finish"])
    g.add_edge("verify", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


class Workflow:
    def __init__(self, deps: Deps, checkpointer: SqliteSaver) -> None:
        self._deps = deps
        self._graph = build_graph(deps, checkpointer)

    def _config(self, run_id: str) -> Any:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": self._deps.max_steps}

    def _drive(self, run_id: str, payload: Any) -> str:
        try:
            self._graph.invoke(payload, self._config(run_id))
        except GraphRecursionError:
            self._deps.store.set_run_status(run_id, "failed", "step limit exceeded")
        return self.status(run_id)

    def start(self, run_id: str) -> str:
        with self._deps.store.run_lock(run_id):
            if self._graph.get_state(self._config(run_id)).created_at is not None:
                return self.status(run_id)  # already started: do not run again
            self._deps.store.create_run(run_id)
            initial: RunState = {
                "run_id": run_id, "status": "running",
                "started_at": self._deps.clock().isoformat(),
            }
            return self._drive(run_id, initial)

    def resume(self, run_id: str) -> str:
        with self._deps.store.run_lock(run_id):
            if not self._graph.get_state(self._config(run_id)).next:
                return self.status(run_id)  # finished or never started: replay is a no-op
            if self.status(run_id) != "awaiting_approval":
                return self.status(run_id)  # failed, denied, cancelled or completed stay put
            if self._deps.store.approval_status(run_id) == "pending":
                return self.status(run_id)  # no human decision yet: keep waiting
            return self._drive(run_id, Command(resume=True))

    def cancel(self, run_id: str) -> str:
        with self._deps.store.run_lock(run_id):
            if not self._deps.store.cancel(run_id):
                return self.status(run_id)  # already finished: refused and audited
            if not self._graph.get_state(self._config(run_id)).next:
                return self.status(run_id)
            return self._drive(run_id, Command(resume=True))  # graph finishes as cancelled

    def status(self, run_id: str) -> str:
        return self._deps.store.run_status(run_id) or "unknown"

    def report(self, run_id: str) -> dict[str, Any] | None:
        values = self._graph.get_state(self._config(run_id)).values
        report = values.get("report") if values else None
        return report if isinstance(report, dict) else None
