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

**Status:** Active. The first slice works locally: it investigates a synthetic latency alert, proposes one action and waits for a person to approve it before a simulated write runs. The tools are simulated, and the model and the link to the evaluation project are stubs. There is no API, UI, real sign-in or deployment.

The target organisation is `forward-deployed-ai-lab` and the current owner is `marmigrace`.

*Where it's heading:* durable, auditable agent workflows that an operations team could let near production. Agents can be as clever as they like. In production, they ask first.

## Contents

- [Why this exists](#why-this-exists)
- [How it works](#how-it-works)
- [Guardrails](#guardrails)
- [Stack](#stack)
- [Roadmap](#roadmap)
- [Getting started](#getting-started)
- [Repository map](#repository-map)
- [Under the hood](#under-the-hood)
- [Checks](#checks)
- [Contributing](#contributing)
- [Security](#security)
- [Licence](#licence)
- [Part of the Forward-Deployed AI Lab](#part-of-the-forward-deployed-ai-lab)

## Why this exists

Agents that can act on production are one hallucination away from an outage. Most demos skip the hard parts: what happens when the process dies halfway, who approved the change and how you prove an unapproved write could not have run.

This project makes those hard parts the product. Each step is saved, so a run can wait for approval and carry on in a new process. A write runs only with a recorded approval that matches the exact action and scope, hasn't expired and hasn't been used.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/diagrams/readme-flow-dark.excalidraw.svg">
  <img alt="Flow from left to right: a synthetic latency alert, then evidence collected read-only and simulated, then hypotheses formed, then one action proposed, then a person's approval recorded, then the action runs once, is verified and is reported." src="./docs/diagrams/readme-flow-light.excalidraw.svg">
</picture>

The diagram shows the full design. This is what exists today:

| Step | Today | Planned |
|---|---|---|
| Start | From the command line, with a synthetic alert | An API |
| Collect evidence | Four simulated read-only tools: metrics, logs, deployments and runbooks | Production integrations, each reviewed separately |
| Form hypotheses and propose | A rule-based stub in place of a model | A model, reached through the [AI Gateway](https://github.com/marmigrace/fdai-ai-gateway) project |
| Approve | On the command line, by a name on a fixed test list | Approvers who sign in, and an approval screen |
| Act and verify | One simulated rollback, run once, then checked | |
| Save state | LangGraph checkpoints, approvals and an audit trail in one SQLite file | |
| Evaluate | A stub that keeps simulated results in memory | The [LLM Evaluation](https://github.com/marmigrace/fdai-llm-evaluation) project |

## Guardrails

- All tools are simulated and all data is synthetic. There are no production integrations.
- The agent can ask for an approval. It has no way to grant one.
- An approval covers one run, one action and one scope. It expires and works once.
- The approver's name is checked against a fixed list. It isn't authentication, so it doesn't prove who approved.
- Anyone who can write to the SQLite file can change its approvals and audit trail.
- Steps, tool calls, retries, run time and model cost are limited. Going over a limit stops the run.
- Resuming a finished run changes nothing.

## Stack

**In use:** Python 3.12, uv, LangGraph with SQLite checkpoints, Pydantic, pytest, Ruff and mypy.

**Planned:** FastAPI, OpenTelemetry, Docker Compose services, Entra ID, managed identity, Bicep and Next.js for the approval screen. PostgreSQL is not approved.

## Roadmap

| | Milestone | State |
|---|---|---|
| **M1** | Architecture, approval boundary, contracts, threat model and ADRs | Written. The ADRs are still marked Proposed |
| **M2** | Local development and quality gates | CI, the runbook and SQLite checkpoints are built. Compose services are planned |
| **M3** | First slice: evidence, approval, one simulated write, restart and replay | Built, run from the command line. The API is planned |
| **M4** | Scenario evaluation, telemetry, Bicep and an optional UI | Planned. The run limits are already built |

The full breakdown is in the [milestones](docs/roadmap/milestones.md).

## Getting started

You need macOS or Linux, and [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the pinned dependencies for you. After that, the slice runs offline with synthetic data.

Start a run, then look at what it wants to do:

```sh
uv sync --all-extras
uv run fdai-workflow start run-1
uv run fdai-workflow show run-1
```

The run stops at `awaiting_approval`. If you resume it now, it stays there and nothing is written.

To approve the action, copy the fingerprint from the `show` output in place of `<fingerprint>`:

```sh
uv run fdai-workflow approve run-1 --approver test-approver-a --fingerprint <fingerprint>
uv run fdai-workflow resume run-1
uv run fdai-workflow report run-1
```

The approval lasts five minutes. The report shows the evidence, the action and the check that latency recovered.

Each command is a new process. The state is kept in `.fdai/workflow.db`, which Git ignores. The [local development runbook](docs/runbooks/local-development.md) covers rejection, expiry, cancellation and cleanup.

## Repository map

| Read | Why |
|---|---|
| [`src/fdai_workflows/`](src/fdai_workflows/) and [`tests/`](tests/) | The workflow, the approval store, the command line and their tests |
| [Solution overview](docs/architecture/solution-overview.md) | Goal, components, data flow and boundaries |
| [Architecture decisions](docs/adr/) | Language, persistence, deployment, observability, contracts |
| Contracts | [`tool-result.schema.json`](contracts/tool-result.schema.json), which the tool results follow, and [`openapi.yaml`](contracts/openapi.yaml), a proposal that isn't served yet |
| [Threat model](docs/threat-model/README.md) | Trust boundaries and risks |
| [Case study requirements](docs/case-study/README.md) | What a published case study must show |
| [Local development](docs/runbooks/local-development.md) | How to run the slice, and its limits |
| [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md) | How to propose changes and report issues |

## Under the hood

Five design decisions are written down as proposed ADRs. Some describe parts that aren't built yet. The persistence decision has an approved amendment: the first slice uses SQLite, and moving to PostgreSQL needs a new decision:

| Decision | What was chosen |
|---|---|
| [Language and orchestration](docs/adr/0001-language-framework.md) | Choose Python 3.12, FastAPI, Pydantic and LangGraph |
| [Persistence](docs/adr/0002-persistence.md) | Use PostgreSQL 16+ for durable checkpoints, run state, approvals and audit records |
| [Deployment](docs/adr/0003-deployment.md) | Docker/Compose for local simulated services |
| [Observability](docs/adr/0004-observability.md) | Use OpenTelemetry and structured logs with trace/run/evidence IDs, tool status, timing, and usage |
| [API and tool contracts](docs/adr/0005-contracts.md) | Publish OpenAPI 3.1 and JSON Schema/Pydantic contracts |

## Checks

```sh
python3 scripts/check.py
```

This checks local Markdown links, lint, types and tests. CI repeats the lint, type and test steps on every pull request, and adds a dependency audit and a secret scan. CodeQL and container scanning are started by hand.

## Contributing

This is a solo-maintained repository. Raise an issue first, then open a pull request that closes it. Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before you start.

## Security

Report a suspected vulnerability privately, as [SECURITY.md](SECURITY.md) describes.

## Licence

Released under the [MIT License](LICENSE).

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

<p align="center"><img src="assets/readme/obie-and-yuki.png" width="120" alt="Cartoon sticker of two long-haired dachshunds peeking over a laptop that shows a green tick: Yuki, cream with red speckles, on the left and Obie, black and tan, on the right. AI-generated with Gemini."><br><sub>Code review by Yuki (left) and Obie (right). Their approval process is mostly snacks. Illustration AI-generated with Gemini.</sub></p>

<p align="center"><a href="https://github.com/marmigrace"><img src="assets/readme/avatar.png" height="120" alt="Marmi's avatar, a marker caricature"></a><br><sub>Built by <a href="https://github.com/marmigrace">Marmi</a>: AI does the heavy lifting, plain code says pass or fail, and a person signs off.</sub></p>
