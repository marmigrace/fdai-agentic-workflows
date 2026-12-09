# Solution overview

## Goal and first slice
A resumable IT latency investigation gathers evidence from simulated read-only tools, forms hypotheses, proposes a remediation, waits for human approval, and verifies the result. Initial acceptance is a synthetic scenario with process restart and a proof that unapproved writes cannot run.

## Architecture
FastAPI owns run/approval/report APIs; a deterministic LangGraph graph coordinates typed application services; PostgreSQL stores checkpoints, transitions, tool results, approval records, and idempotency state. Mock metrics/log/deployment/runbook/ticket services support local demo. Next.js review UI is optional for the first slice.

## Safety and operations
Write execution is gated by a persisted, unexpired approval matching action and scope, approver identity, and idempotency key. Bound steps, model calls, retries, duration and cost. Persist errors as state, support cancellation, and make replay non-mutating. Use Entra ID and managed identity only in deployed environments; no production credentials. Synthetic data only.