"""Local stub interfaces for FDAI-01 (gateway) and FDAI-02 (evaluation).

Both are Protocols so the real contract versions can replace the stubs later.
Stubs are deterministic, make no network calls and are labelled simulated.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .models import Hypothesis, ProposedAction


@dataclass(frozen=True)
class GatewayResponse:
    """Untrusted model output. The workflow validates it before use."""

    hypotheses: list[dict[str, Any]]
    action: dict[str, Any]
    cost_units: int = 0
    simulated: bool = True


class ModelGateway(Protocol):
    def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse: ...


class EvalSink(Protocol):
    def record(self, run_id: str, metrics: dict[str, Any]) -> None: ...


class StubGateway:
    """Rule-based stand-in for a model call. No model, no network."""

    def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
        by_source = {e["source"]: e for e in evidence}
        deploy = by_source.get("synthetic-deployments")
        metrics = by_source.get("synthetic-metrics")
        ids = [e["evidence_id"] for e in (metrics, deploy) if e]
        bad = deploy is not None and deploy["data"].get("version") == "v2-bad"
        if not (bad and ids):
            return GatewayResponse(
                hypotheses=[Hypothesis(summary="no clear cause", evidence_ids=ids or ["none"])
                            .model_dump()],
                action={"action": "none", "scope": "none"},
            )
        return GatewayResponse(
            hypotheses=[
                Hypothesis(
                    summary="latency rise follows deployment v2-bad",
                    evidence_ids=ids,
                ).model_dump()
            ],
            action=ProposedAction(
                action="rollback_deployment", scope="synthetic-checkout-api"
            ).model_dump(),
        )


@dataclass
class MemoryEvalSink:
    records: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def record(self, run_id: str, metrics: dict[str, Any]) -> None:
        self.records.append((run_id, metrics))


class JsonlEvalSink:
    """Appends simulated results as JSON lines. Holds no prompt or completion text."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def record(self, run_id: str, metrics: dict[str, Any]) -> None:
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"run_id": run_id, "simulated": True, **metrics}) + "\n")
