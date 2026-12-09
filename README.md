<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
  <img src="assets/readme/hero-light.svg" width="100%" alt="Agentic Workflows, part of the Forward-Deployed AI Lab: durable, auditable IT operations investigations. A latency alert triggers read-only evidence gathering and one proposed action, which runs once only after a scoped human approval.">
</picture>

<h1 align="center">Agentic Workflows</h1>

<p align="center">
  <img src="https://img.shields.io/badge/lab-Forward--Deployed%20AI-2B6A8F?style=flat-square" alt="Forward-Deployed AI Lab">
  <img src="https://img.shields.io/badge/status-proposal%2C%20no%20code%20yet-B26B00?style=flat-square" alt="Status: proposal, no code yet">
  <img src="https://img.shields.io/badge/data-synthetic%20only-A0473A?style=flat-square" alt="Data: synthetic only">
  <img src="https://img.shields.io/badge/project-Agentic%20Workflows-5B6773?style=flat-square" alt="Project: Agentic Workflows">
</p>

<p align="center">
  <a href="#why-this-exists">Why</a> ·
  <a href="#how-it-will-work">How it works</a> ·
  <a href="#guardrails">Guardrails</a> ·
  <a href="#roadmap">Roadmap</a> ·
  <a href="#repository-map">Map</a> ·
  <a href="#part-of-the-forward-deployed-ai-lab">The lab</a>
</p>

**Agents that investigate fast, and never touch production without a human yes.**

*Where it's heading:* durable, auditable agent workflows that an operations team could actually let near production.

> **Status:** architecture and contract proposal; nothing is implemented yet. Target organisation `forward-deployed-ai-lab`; current owner `marmigrace`. Everything below is the plan, not a result.

## Why this exists

Agents that can act on production are one hallucination away from an outage. Most demos skip the hard parts: what happens when the process dies halfway, who approved the change, and how you prove an unapproved write could never have run.

This project makes those hard parts the product. A deterministic LangGraph graph drives the investigation, PostgreSQL checkpoints every step, and a write only executes against a persisted, unexpired approval that matches the action, scope, approver and idempotency key.

## How it will work

```mermaid
flowchart LR
    A["Synthetic latency<br/>alert"]
    B["Collect evidence<br/>read-only, simulated"]
    C["Form hypotheses"]
    D["Propose one<br/>action"]
    E["Human approval<br/>recorded"]
    F(["Run once,<br/>verify, report"])
    A --> B --> C --> D --> E --> F
    classDef step fill:#E3EEF5,stroke:#2B6A8F,color:#14202B
    classDef ok fill:#E2F2EA,stroke:#2E7D5B,color:#14202B
    class A,B,C,D,E step
    class F ok
```

**First slice:** Resume a synthetic latency investigation after restart; collect mocked metrics, logs, deployments and runbooks; propose one action; prove a write cannot execute without a valid approval record.

## Guardrails

- All tools are simulated and data is synthetic; no production integrations.
- Writes are gated by a persisted approval matching action, scope, approver and idempotency key.
- Steps, model calls, retries, duration and cost are bounded.
- Errors persist as state; cancellation is supported and replay is non-mutating.
- Entra ID and managed identity only in deployed environments; no production credentials.

## Planned stack

Python 3.12 · FastAPI · LangGraph · PostgreSQL checkpoints · Pydantic tool contracts · OpenTelemetry · Docker Compose · Next.js (approval UI only)

Review the architecture, ADRs, contracts, threat model and milestones before implementing.

Once code lands, the standard targets are `make bootstrap`, `make lint`, `make typecheck`, `make test`, `make test-integration`, `make up`, `make down`, `make build`, `make security-scan`.

## Under the hood

Five design decisions are already written down as proposed ADRs:

| Decision | What was chosen |
|---|---|
| [Language and orchestration](docs/adr/0001-language-framework.md) | Choose Python 3.12, FastAPI, Pydantic and LangGraph |
| [Persistence](docs/adr/0002-persistence.md) | Use PostgreSQL 16+ for durable checkpoints, run state, approvals and audit records |
| [Deployment](docs/adr/0003-deployment.md) | Docker/Compose for local simulated services |
| [Observability](docs/adr/0004-observability.md) | Use OpenTelemetry and structured logs with trace/run/evidence IDs, tool status, timing, and usage |
| [API and tool contracts](docs/adr/0005-contracts.md) | Publish OpenAPI 3.1 and JSON Schema/Pydantic contracts |

**Quality gates already in `.github/workflows/`:** CI, CodeQL code scanning, container image scanning and a release workflow; most jobs only do real work once code exists. A dev container, Docker Compose file and `.env.example` are ready for local development.

**Engineering on show:** durable agent orchestration, checkpoint and replay safety, human-in-the-loop approval design, idempotent writes, OpenTelemetry tracing.

## Roadmap

| | Milestone |
|---|---|
| **M1** | Review architecture and contracts |
| **M2** | Local development and quality gates |
| **M3** | First vertical slice (after M1 review) |
| **M4** | Evaluation and deployment |

Full breakdown: [milestones](docs/roadmap/milestones.md).

## Repository map

| Read | Why |
|---|---|
| [Solution overview](docs/architecture/solution-overview.md) | Goal, components, data flow and boundaries |
| [Architecture decisions](docs/adr/) | Language, persistence, deployment, observability, contracts |
| Contracts | [`openapi.yaml`](contracts/openapi.yaml), [`tool-result.schema.json`](contracts/tool-result.schema.json) |
| [Threat model](docs/threat-model/README.md) | Trust boundaries and risks |
| [Case study requirements](docs/case-study/README.md) | What a published case study must show |
| Runbooks | [local development](docs/runbooks/local-development.md) |
| [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | How to propose changes and report issues |

## Part of the Forward-Deployed AI Lab

Nine small, honest projects that show how AI gets deployed inside an enterprise: governed, measured and safe to run.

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

<p align="center"><a href="https://github.com/marmigrace"><img src="assets/readme/avatar.png" height="120" alt="Marmi's avatar, a marker caricature"></a><br><sub>Built by <a href="https://github.com/marmigrace">Marmi</a>: AI does the heavy lifting, plain code says pass or fail, and a person signs off.</sub></p>
