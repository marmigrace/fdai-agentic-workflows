# Solution overview

## Goal and first slice
A resumable IT latency investigation gathers evidence from simulated read-only tools, forms hypotheses, proposes a remediation, waits for human approval, and verifies the result. Initial acceptance is a synthetic scenario with process restart and a proof that unapproved writes cannot run.

## Status
Implemented and mock-tested (FDAI-04): the LangGraph graph, SQLite checkpoint and approval store, synthetic tools, local CLI. Planned, not built: FastAPI run/approval/report API (the [OpenAPI contract](../../contracts/openapi.yaml) is unchanged and not served), OpenTelemetry, Compose services, Next.js UI, PostgreSQL (not approved).

## Architecture (implemented)
```text
start -> collect_evidence -> hypothesise -> request_approval -> await_approval -> execute -> verify -> finish
              |                 |                                  (interrupt)       |
              +---- any failure, limit, refusal or cancel ---------------------------+--> finish
```
- `graph.py`: routing only. Nodes call code-side checks and fail closed (`failed`, `denied`, `cancelled`).
- `tools.py`: allow-list of four read-only tools, schema validation (mirrors `contracts/tool-result.schema.json`), call, retry and time bounds. Tool output is data, never instructions.
- `store.py`: SQLite tables for runs, approvals, audit, mock service and applied writes. `AgentPort` is the only surface the graph gets. It can request an approval and ask to execute, but it cannot grant or reject one.
- `stubs.py`: local replacements for FDAI-01 and FDAI-02 (below).
- LangGraph `SqliteSaver` stores checkpoints in the same SQLite file, so a new process resumes at the pending approval.

## Approval boundary
1. The agent proposes one action. Code checks it against a fixed action and scope allow-list, then stores a pending request in the `approvals` row keyed on `run_id`. The SHA-256 fingerprint hashes the action and scope only. The binding to one run comes from that row, not from the fingerprint. The row also holds an idempotency key.
2. A human decision (`Store.decide`) needs a `human` principal on a fixed approver list, the matching fingerprint and scope, a run that is `awaiting_approval`, and a lifetime of 1 to 900 seconds. A decision is final. The CLI requires `--fingerprint` copied from `show`, so the approver confirms the exact action.
3. `Store.execute_approved` runs in one `BEGIN IMMEDIATE` transaction. It checks the run is `awaiting_approval`, fingerprint, status `granted` and not expired, marks the approval `consumed`, inserts the idempotency key, then applies the mock write. Any failed check denies and writes an audit row.
   Crash replay: if the write committed but the checkpoint was lost, the node runs again. The approval is `consumed` and `applied_writes` holds its key for the same run, action and scope, so the store returns `already applied` (`executed` true, no new write, audit `write_replayed`) and the graph goes on to verify. Without that record, a consumed approval is denied.
4. The `resume` value passed to the graph is ignored. Tool output and model output are never read as a decision.

## Local stub interfaces (swap points)
- `ModelGateway.propose(evidence) -> GatewayResponse` stands in for the FDAI-01 gateway. The output is untrusted and validated (schema, allow-list, evidence ids, cost bound). `StubGateway` is rule-based.
- `EvalSink.record(run_id, metrics)` stands in for FDAI-02. Records are labelled `simulated`. `MemoryEvalSink` and `JsonlEvalSink` exist. No prompt or completion text is recorded.
When the FDAI-01 and FDAI-02 contract versions are merged, implement these two Protocols against them. The workflow code does not change.

## Safety and operations
Steps (graph recursion limit), tool calls, tool retries, tool timeout, run duration and model cost units are bounded; exceeding any of them fails closed. The run duration limit (60 s) counts active time only: the clock restarts when the run resumes after the human wait, so a slow approval does not fail the run. It is checked when each action node starts, not during a node. Run states `completed`, `failed`, `denied` and `cancelled` are final: `resume` and `cancel` leave them unchanged (a refused cancel is audited as `cancel_refused`). `start`, `resume` and `cancel` for one run are serialised by a file lock beside the database. Errors persist as state and as audit rows. Cancellation stops the action. Replay of a finished run does not mutate. Entra ID and managed identity remain the plan for deployed environments; none is used here. Synthetic data only.

## Single-agent baseline
The graph is one deterministic supervisor with no specialist agents. The optional multi-agent comparison from the issue is not built.
