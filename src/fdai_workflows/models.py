"""Typed boundary models. Mirrors contracts/tool-result.schema.json (read-only contract)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# Code-side allow-lists. The model proposes; these decide.
ALLOWED_ACTIONS = frozenset({"rollback_deployment"})
ALLOWED_SCOPES = frozenset({"synthetic-checkout-api"})
MAX_DATA_BYTES = 4096


class ToolResult(BaseModel):
    """One validated tool result. Field set equals the published JSON Schema."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["success", "failure"]
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]{1,48}$")
    source: str = Field(min_length=1, max_length=64)
    observed_at: datetime
    data: dict[str, Any]
    error: dict[str, Any] | None

    def model_post_init(self, __context: object) -> None:
        if len(json.dumps(self.data, default=str)) > MAX_DATA_BYTES:
            raise ValueError("tool data exceeds size bound")


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(min_length=1, max_length=300)
    evidence_ids: list[str] = Field(min_length=1)


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    action: str
    scope: str

    def fingerprint(self) -> str:
        """Stable hash of the exact action and scope an approval is bound to."""
        body = json.dumps({"action": self.action, "scope": self.scope}, sort_keys=True)
        return hashlib.sha256(body.encode()).hexdigest()


MODEL_FIELD_NAMES = frozenset(
    name for model in (ToolResult, Hypothesis, ProposedAction) for name in model.model_fields
)


@dataclass(frozen=True)
class Principal:
    """Test-only identity. `kind` is asserted by the caller, not authenticated."""

    kind: Literal["human", "agent", "tool"]
    id: str
