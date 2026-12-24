<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
  <img src="assets/readme/hero-light.svg" width="100%" alt="Agentic Workflows, part of the Forward-Deployed AI Lab: durable, auditable IT operations investigations. A latency alert triggers read-only evidence gathering and one proposed action, which runs once only after a scoped human approval.">
</picture>

<h1 align="center">Agentic Workflows</h1>

<p align="center">
  <img src="https://img.shields.io/badge/lab-Forward--Deployed%20AI-2B6A8F?style=flat-square" alt="Forward-Deployed AI Lab">
  <img src="https://img.shields.io/badge/status-first%20slice%2C%20mock--tested-B26B00?style=flat-square" alt="Status: first slice, mock-tested">
  <img src="https://img.shields.io/badge/data-synthetic%20only-A0473A?style=flat-square" alt="Data: synthetic only">
  <img src="https://img.shields.io/badge/project-Agentic%20Workflows-5B6773?style=flat-square" alt="Project: Agentic Workflows">
</p>

**Agents that investigate, and that need a human yes before they touch production.**

It's heading towards durable, auditable agent workflows that an operations team could let near production. Agents can be as clever as they like. In production, they ask first.

**Status:** Active. The first slice (FDAI-04) is implemented and tested against simulated tools only. The API, UI, OpenTelemetry and deployment are still a proposal. The gateway (FDAI-01) and evaluation (FDAI-02) interfaces are local stubs.

The target organisation is `forward-deployed-ai-lab` and the current owner is `marmigrace`. Sections marked planned are not built.

## Contents

- [Why this exists](#why-this-exists)
- [How it will work](#how-it-will-work)
- [Guardrails](#guardrails)
- [Stack](#stack)
- [Roadmap](#roadmap)
- [Getting started](#getting-started)
- [Repository map](#repository-map)
- [Under the hood](#under-the-hood)
- [Contributing](#contributing)
- [Licence](#licence)
- [Part of the Forward-Deployed AI Lab](#part-of-the-forward-deployed-ai-lab)

## Why this exists

Agents that can act on production are one hallucination away from an outage. Most demos skip the hard parts: what happens when the process dies halfway, who approved the change and how you prove an unapproved write could not have run.

This project makes those hard parts the product. A deterministic LangGraph graph drives the investigation and a SQLite checkpoint store saves every step. A write executes only against a persisted, unexpired, single-use approval that matches the exact action and scope. The approver and idempotency key are recorded with it. PostgreSQL is not approved for this slice.

## How it will work

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/diagrams/readme-flow-dark.excalidraw.svg">
  <img alt="Flow from left to right: a synthetic latency alert, then evidence collected read-only and simulated, then hypotheses formed, then one action proposed, then a person's approval recorded, then the action runs once, is verified and is reported." src="./docs/diagrams/readme-flow-light.excalidraw.svg">
</picture>

The first slice resumes a synthetic latency investigation after restart and collects mocked metrics, logs, deployments and runbooks. It proposes one action and the tests show that the mock write cannot run without a valid approval record. All of it is simulated: no real writes, identities, models or cloud.

## Guardrails

- All tools are simulated and data is synthetic, with no production integrations.
- Writes are gated by a persisted approval matching action, scope, approver and idempotency key.
- Steps, model calls, retries, duration and cost are bounded.
- Errors persist as state. Cancellation is supported and replay is non-mutating.
- Entra ID and managed identity only in deployed environments, with no production credentials.

## Stack

Implemented: Python 3.12, uv with a pinned lockfile, LangGraph with SQLite checkpoints, Pydantic models, a small local CLI, pytest, Ruff and mypy.

Planned and not built: FastAPI, OpenTelemetry, Docker Compose services and Next.js (approval UI only). PostgreSQL is not approved.

## Roadmap

| | Milestone |
|---|---|
| **M1** | Review architecture and contracts |
| **M2** | Local development and quality gates |
| **M3** | First vertical slice (after M1 review) |
| **M4** | Evaluation and deployment |

The full breakdown is in the [milestones](docs/roadmap/milestones.md).

## Getting started

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). Run the whole slice locally with synthetic data:

```sh
uv sync --all-extras
uv run fdai-workflow --db .fdai/w.db start run-1     # stops at awaiting_approval
uv run fdai-workflow --db .fdai/w.db show run-1      # copy the fingerprint
uv run fdai-workflow --db .fdai/w.db approve run-1 --approver test-approver-a --fingerprint <fingerprint>
uv run fdai-workflow --db .fdai/w.db resume run-1    # runs the mock write once, verifies
uv run fdai-workflow --db .fdai/w.db report run-1
```

The [runbook](docs/runbooks/local-development.md) covers rejection, expiry, cancellation and cleanup. Checks: `python3 scripts/check.py`.

The standard targets are `make bootstrap`, `make lint`, `make typecheck`, `make test`, `make test-integration`, `make up`, `make down`, `make build` and `make security-scan`.

## Repository map

| Read | Why |
|---|---|
| [Solution overview](docs/architecture/solution-overview.md) | Goal, components, data flow and boundaries |
| [Architecture decisions](docs/adr/) | Language, persistence, deployment, observability, contracts |
| Contracts | [`openapi.yaml`](contracts/openapi.yaml), [`tool-result.schema.json`](contracts/tool-result.schema.json) |
| [Threat model](docs/threat-model/README.md) | Trust boundaries and risks |
| [Case study requirements](docs/case-study/README.md) | What a published case study must show |
| Runbooks | [local development](docs/runbooks/local-development.md) |
| [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md) | How to propose changes and report issues |

## Under the hood

Five design decisions are already written down as proposed ADRs:

| Decision | What was chosen |
|---|---|
| [Language and orchestration](docs/adr/0001-language-framework.md) | Choose Python 3.12, FastAPI, Pydantic and LangGraph |
| [Persistence](docs/adr/0002-persistence.md) | Use PostgreSQL 16+ for durable checkpoints, run state, approvals and audit records |
| [Deployment](docs/adr/0003-deployment.md) | Docker/Compose for local simulated services |
| [Observability](docs/adr/0004-observability.md) | Use OpenTelemetry and structured logs with trace/run/evidence IDs, tool status, timing, and usage |
| [API and tool contracts](docs/adr/0005-contracts.md) | Publish OpenAPI 3.1 and JSON Schema/Pydantic contracts |

The quality gates already in `.github/workflows/` are CI, CodeQL code scanning, container image scanning and a release workflow. Most jobs only do real work once code exists. A dev container, Docker Compose file and `.env.example` are ready for local development.

## Contributing

Changes start with an issue. Open a pull request that closes it, and run `make lint typecheck test` before you push. Read [AGENTS.md](AGENTS.md) for the agent instructions and [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution rules. To report a suspected vulnerability, follow [SECURITY.md](SECURITY.md).

## Licence

No licence is granted. All rights reserved.

## Part of the Forward-Deployed AI Lab

Nine small, honest projects that show how AI gets deployed inside an enterprise.

| | Project | What it shows |
|---|---|---|
|  | [Enterprise RAG](https://github.com/marmigrace/fdai-enterprise-rag) | Policy answers with verified citations |
| ⭐ | **Agentic Workflows** | Durable investigations, human-approved writes |
|  | [Multi-Agent Research](https://github.com/marmigrace/fdai-multi-agent-research) | Cited reports; does more agents help? |
|  | [LLM Evaluation](https://github.com/marmigrace/fdai-llm-evaluation) | Reproducible evals for RAG and agents |
|  | [AI Gateway](https://github.com/marmigrace/fdai-ai-gateway) | One governed front door to model APIs |
|  | [AI FinOps](https://github.com/marmigrace/fdai-ai-finops) | What AI costs, and what it delivered |
|  | [Incident Investigator](https://github.com/marmigrace/fdai-incident-investigator) | Read-only, evidence-backed incident analysis |
|  | [Enterprise Integration](https://github.com/marmigrace/fdai-enterprise-integration) | Event-driven contract processing |
|  | [FDAI Portfolio](https://github.com/marmigrace/fdai-portfolio) | The catalogue and case studies for all nine |

---

<p align="center"><img src="assets/readme/obie-and-yuki.png" width="120" alt="Cartoon sticker of two long-haired dachshunds peeking over a laptop that shows a green tick: Yuki, cream with red speckles, on the left and Obie, black and tan, on the right. AI-generated with Gemini."><br><sub>Code review by Yuki (left) and Obie (right). Their approval process is mostly snacks. Illustration AI-generated with Gemini.</sub></p>

<p align="center"><a href="https://github.com/marmigrace"><img src="assets/readme/avatar.png" height="120" alt="Marmi's avatar, a marker caricature"></a><br><sub>Built by <a href="https://github.com/marmigrace">Marmi</a>: AI does the heavy lifting, plain code says pass or fail, and a person signs off.</sub></p>
