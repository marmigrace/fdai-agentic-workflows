# Repository instructions

Read [AGENTS.md](../AGENTS.md) first, starting with its Start here section.

Read `docs/architecture/solution-overview.md`, ADRs, contracts, and threat model before implementation. This repository is a proposal until architecture and contracts are reviewed; then implement only the first approved vertical slice.

Use Python 3.12, FastAPI, Pydantic, LangGraph, PostgreSQL-backed checkpoints, `uv`, Ruff, mypy, pytest, structlog, and OpenTelemetry. Keep workflow/domain logic independently testable. Every tool has typed inputs/outputs and returns status, evidence ID, source, observed time, data, and explicit error. Persist state transitions and tool results.

The MVP tools are simulated. No write-capable tool may execute without a valid approval ID, approver, idempotency key, expiry, permitted action, and scope. Enforce step/model/retry/time/cost bounds, cancellation, timeout, replay safety, and restart recovery. Tool failures are explicit state, never hidden. Synthetic data only; no prompts in logs. Update contracts, tests, threat model, and runbooks with behavior changes. Never claim exactly-once mutations.