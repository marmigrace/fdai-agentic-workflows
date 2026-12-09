# Proposed milestones and issue breakdown

## M1 — Review architecture and contracts
Review state graph, approval boundary, tool/result schemas, persistence model, threat model, and ADRs.

## M2 — Local development and quality gates
Add package/dependency configuration, Compose/PostgreSQL checkpoint store, dev container, runbooks, CI and security checks.

## M3 — First vertical slice (after M1 review)
1. Start synthetic latency investigation through API.
2. Collect mocked read-only telemetry with evidence IDs.
3. Persist graph state, tool results, and approval request.
4. Verify unapproved action is denied; record scoped approval and execute one simulated idempotent write.
5. Prove restart recovery, replay safety, cancellation, and evidence-linked report.

## M4 — Evaluation and deployment
Add scenario evaluation, limits/telemetry, Bicep and optional UI. Production integrations remain separately reviewed.