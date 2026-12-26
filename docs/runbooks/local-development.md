# Local development runbook

Everything is local, synthetic and simulated. No production integrations, real identities, live models, cloud access or write-capable credentials are used or permitted. Do not bypass approval checks.

## Setup and checks

Needs Python 3.12 and uv.

```sh
uv sync --all-extras          # frozen to uv.lock when you add --frozen
python3 scripts/check.py      # links, Ruff, mypy, pytest
uv run pytest tests/unit tests/contract   # make test
uv run pytest tests/integration           # make test-integration
```

`make up` and `compose.yaml` still describe the proposed PostgreSQL service. They are not used by this slice, because PostgreSQL is not approved.

## Run the investigation by hand

Each command is a new process, so the SQLite file carries all state. Use any run id and database path (`.fdai/` is git-ignored).

```sh
DB=.fdai/demo.db
uv run fdai-workflow --db $DB start run-1       # collects evidence, proposes, waits
uv run fdai-workflow --db $DB show run-1        # action, scope, fingerprint to review
uv run fdai-workflow --db $DB resume run-1      # still awaiting_approval: nothing runs
uv run fdai-workflow --db $DB approve run-1 --approver test-approver-a --fingerprint <from show> --ttl 300
uv run fdai-workflow --db $DB resume run-1      # one mock write, then verification
uv run fdai-workflow --db $DB report run-1      # evidence-linked report
```

Other outcomes:

- `reject run-1 --approver test-approver-a --fingerprint <from show>`, then `resume`: status `denied`, no write.
- Wait past `--ttl` seconds, then `resume`: status `denied` (expired), no write.
- `cancel run-1` at any time before the write: status `cancelled`, no write.
- `resume` or `start` on a finished run changes nothing. `cancel` on a finished run is refused and audited; `cancel` on an unknown run id is refused without an audit row.
- If a process dies after approval, the run still shows `awaiting_approval`. Run `resume`: it completes the run without a second write. Do not `cancel`: after a committed write, that records the run as cancelled with no execution although one write exists.
- If a process dies before approval, the run stays `running` and `resume` refuses it. Run `cancel` to close it. Check `applied_writes` first.
- The run lock uses `fcntl`, so the CLI runs on macOS and Linux only.
- A wrong fingerprint is refused with exit code 2.
- Time spent waiting for the approval does not count against the 60 s run limit.
- An approver id outside the fixed test list is refused with exit code 2.

The approver id is a test label, not authentication. The service under test is a row in the SQLite file (`synthetic-checkout-api`, version `v2-bad` becomes `v1-good`).

## Cleanup

Delete the database file, its `-wal` and `-shm` files and the `.lock-*` files next to it under `.fdai/`. Nothing else is created.

## Stubs for FDAI-01 and FDAI-02

`ModelGateway` and `EvalSink` in `src/fdai_workflows/stubs.py` are the swap points. See [the solution overview](../architecture/solution-overview.md).
