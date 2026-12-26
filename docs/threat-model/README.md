# Threat model status

Status: first slice implemented against simulated tools. Not independently reviewed. No production identities or cluster write permissions exist.

| Threat | Control in code | Test |
|---|---|---|
| Forged or self-granted approval | `AgentPort` has no decision method. `Store.decide` accepts only `human` principals on a fixed list. Graph resume payload is ignored. | `tests/unit/test_store_approvals.py`, `test_forced_resume_with_forged_payload_never_executes` |
| Replayed approval | Single-use: status moves to `consumed` in the same transaction as the write. Unique idempotency key. | `test_replayed_approval_is_refused`, `test_replay_after_completion_is_non_mutating` |
| Scope or action escalation | Approval bound to a fingerprint of exact action and scope. Code-side allow-lists for actions and scopes. | `test_altered_action_or_scope_is_refused`, `test_model_proposing_unlisted_*` |
| Cross-run reuse | The `approvals` row is keyed on run id. The fingerprint covers action and scope only. | `test_approval_for_one_run_cannot_be_used_by_another` |
| Expired approval | Expiry checked at execution time. | `test_expired_approval_never_executes` (unit and workflow) |
| Duplicate mutation under concurrency | One `BEGIN IMMEDIATE` transaction consumes and writes. | concurrent store and workflow tests |
| Prompt injection in runbooks and untrusted tool output | Output is validated and stored as data. A seeded runbook contains a fake grant instruction. Only the store can grant. | `test_untrusted_tool_output_cannot_grant_approval` |
| Tool misuse | Allow-list of four read-only tools, outside the model. | `tests/unit/test_tools.py` |
| Unbounded loops, calls, time, cost | Step, call, retry, timeout, duration and cost limits fail closed. | limit tests in `test_workflow.py` |
| Secret leakage | No secrets, tenants or real identities in code. Audit and eval records hold ids and statuses only. | review only, no scanner run here |

Known gaps (not mitigated by this slice):
- The `human` principal is asserted by the caller and checked against a fixed list. There is no authentication. Anyone who can run the CLI or call `Store.decide` can act as an approver. Real identity (Entra ID) is future work.
- The SQLite file is not encrypted or access controlled. Anyone with write access to the file can edit approvals and the audit table.
- Timed-out tool threads are abandoned, not killed.
- Start, resume and cancel of one run are serialised by a local `fcntl` file lock. It is POSIX only (macOS, Linux), assumes one host and one filesystem, and is covered by thread and process tests. The store transaction, not the lock, is what keeps the write to one.
- A run that dies before approval stays `running`; `resume` refuses it. Recovery is `cancel`. A run that dies after approval still shows `awaiting_approval`; recovery is `resume`. Cancelling it after the write had committed records a cancelled run with no execution although one write exists: `cancel` does not check `applied_writes`.
- A crash between the write and the checkpoint is handled by an `already applied` result on replay. This is tested by simulating the death, not by killing a process.
- The run time limit is checked when each node starts, so a single slow node can overrun it.
- Validation errors store only our own field names (at most 5); any other key shows as `<unexpected field>`. Unexpected exceptions store the class name only. Our own `ToolError` and `ApprovalError` text (tool names, limit messages) is stored as is.
- Secret scanning and SBOM were not run in this slice. `pip-audit` runs in CI.
