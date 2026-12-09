# fdai-agentic-workflows

Durable, auditable IT operations investigations with evidence collection and human approval before any write.

**Status:** Architecture and contract proposal; no workflow implementation yet. **Portfolio target:** `forward-deployed-ai-lab`; current owner: `marmigrace`.

## First slice
Resume a synthetic latency investigation after restart; collect mocked metrics/logs/deployments/runbooks; propose one action; prove a write cannot execute without a valid approval record. No production integrations.

## Baseline
Python 3.12, FastAPI, LangGraph, PostgreSQL checkpoints, Pydantic tool contracts, OpenTelemetry, Docker Compose; TypeScript/Next.js only for the approval UI. Start with `make bootstrap`, `make lint`, `make typecheck`, `make test`, `make test-integration`, `make up`, `make down`, `make build`, `make security-scan`.

See `docs/architecture/solution-overview.md`, `docs/adr/`, `contracts/openapi.yaml`, and `docs/roadmap/milestones.md`. All tools are simulated and synthetic data only.