"""SQLite store: approvals, audit log, run status and the mock service.

All approval decisions run inside one BEGIN IMMEDIATE transaction, outside any
model. Execution consumes the approval and applies the mock write in the same
transaction, so a write happens at most once.
"""

from __future__ import annotations

import fcntl
import hashlib
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import ALLOWED_ACTIONS, ALLOWED_SCOPES, Principal, ProposedAction

TEST_APPROVERS = frozenset({"test-approver-a", "test-approver-b"})
MAX_APPROVAL_TTL_SECONDS = 900
SEED_TARGET = "synthetic-checkout-api"
BAD_VERSION = "v2-bad"
GOOD_VERSION = "v1-good"

Clock = Callable[[], datetime]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY, status TEXT NOT NULL, detail TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals(
  approval_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, action TEXT NOT NULL,
  scope TEXT NOT NULL, fingerprint TEXT NOT NULL, idempotency_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK(status IN ('pending','granted','rejected','consumed')),
  approver TEXT, expires_at TEXT, decided_at TEXT, consumed_at TEXT);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, at TEXT NOT NULL,
  event TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS service_state(target TEXT PRIMARY KEY, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applied_writes(
  idempotency_key TEXT PRIMARY KEY, run_id TEXT NOT NULL, action TEXT NOT NULL,
  scope TEXT NOT NULL, applied_at TEXT NOT NULL);
"""


class ApprovalError(Exception):
    """A human approval or rejection was refused. The reason is safe to show."""


@dataclass(frozen=True)
class ExecutionResult:
    executed: bool
    reason: str


def utc_now() -> datetime:
    return datetime.now(UTC)


class Store:
    def __init__(
        self,
        path: Path,
        clock: Clock = utc_now,
        approvers: frozenset[str] = TEST_APPROVERS,
    ) -> None:
        self._path = str(path)
        self._clock = clock
        self._approvers = approvers
        conn = sqlite3.connect(self._path, timeout=10)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO service_state VALUES (?, ?)", (SEED_TARGET, BAD_VERSION)
            )
            conn.commit()
        finally:
            conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def run_lock(self, run_id: str) -> Iterator[None]:
        """Serialise start, resume and cancel of one run across threads and processes."""
        name = hashlib.sha256(run_id.encode()).hexdigest()[:16]
        with open(f"{self._path}.lock-{name}", "w") as handle:  # noqa: PTH123
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _now(self) -> datetime:
        return self._clock()

    def _audit(self, db: sqlite3.Connection, run_id: str, event: str, detail: str) -> None:
        db.execute(
            "INSERT INTO audit(run_id, at, event, detail) VALUES (?,?,?,?)",
            (run_id, self._now().isoformat(), event, detail),
        )

    # runs -----------------------------------------------------------------
    def create_run(self, run_id: str) -> None:
        with self._tx() as db:
            db.execute(
                "INSERT OR IGNORE INTO runs VALUES (?,?,?,?)",
                (run_id, "running", "", self._now().isoformat()),
            )
            self._audit(db, run_id, "run_started", "")

    def set_run_status(self, run_id: str, status: str, detail: str = "") -> None:
        """Set status. Completed, failed, denied and cancelled runs never change again."""
        with self._tx() as db:
            db.execute(
                "UPDATE runs SET status=?, detail=? WHERE run_id=? "
                "AND status NOT IN ('completed','failed','denied','cancelled')",
                (status, detail, run_id),
            )
            self._audit(db, run_id, f"status:{status}", detail)

    def run_status(self, run_id: str) -> str | None:
        with self._tx() as db:
            row = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return None if row is None else str(row["status"])

    def cancel(self, run_id: str) -> bool:
        """Cancel a run that is not finished. Returns False (and audits) if refused."""
        with self._tx() as db:
            changed = db.execute(
                "UPDATE runs SET status='cancelled' WHERE run_id=? "
                "AND status NOT IN ('completed','failed','denied','cancelled')",
                (run_id,),
            ).rowcount
            self._audit(db, run_id, "cancelled" if changed else "cancel_refused", "")
        return changed == 1

    # audit / state ---------------------------------------------------------
    def audit_events(self, run_id: str) -> list[tuple[str, str]]:
        with self._tx() as db:
            rows = db.execute(
                "SELECT event, detail FROM audit WHERE run_id=? ORDER BY seq", (run_id,)
            ).fetchall()
        return [(str(r["event"]), str(r["detail"])) for r in rows]

    def record_audit(self, run_id: str, event: str, detail: str = "") -> None:
        with self._tx() as db:
            self._audit(db, run_id, event, detail)

    def service_version(self, target: str = SEED_TARGET) -> str:
        with self._tx() as db:
            row = db.execute(
                "SELECT version FROM service_state WHERE target=?", (target,)
            ).fetchone()
        return str(row["version"])

    def write_count(self) -> int:
        with self._tx() as db:
            return int(db.execute("SELECT COUNT(*) FROM applied_writes").fetchone()[0])

    def approval_status(self, run_id: str) -> str | None:
        with self._tx() as db:
            row = db.execute("SELECT status FROM approvals WHERE run_id=?", (run_id,)).fetchone()
        return None if row is None else str(row["status"])

    # approvals: agent side -------------------------------------------------
    def request_approval(self, run_id: str, action: ProposedAction) -> str:
        """Record a pending request. Idempotent per run. Grants nothing."""
        if action.action not in ALLOWED_ACTIONS or action.scope not in ALLOWED_SCOPES:
            raise ApprovalError("action or scope not on the code-side allow-list")
        approval_id = f"apr-{uuid.uuid4().hex[:12]}"
        with self._tx() as db:
            existing = db.execute(
                "SELECT approval_id FROM approvals WHERE run_id=?", (run_id,)
            ).fetchone()
            if existing is not None:
                return str(existing["approval_id"])
            db.execute(
                "INSERT INTO approvals(approval_id, run_id, action, scope, fingerprint,"
                " idempotency_key, status) VALUES (?,?,?,?,?,?, 'pending')",
                (
                    approval_id, run_id, action.action, action.scope,
                    action.fingerprint(), f"{run_id}:{action.fingerprint()[:16]}",
                ),
            )
            self._audit(db, run_id, "approval_requested", action.fingerprint()[:12])
        return approval_id

    def execute_approved(self, run_id: str, action: ProposedAction) -> ExecutionResult:
        """Consume a valid approval and apply the mock write, atomically. Else deny."""
        with self._tx() as db:
            reason = self._check_and_consume(db, run_id, action)
            event = {"ok": "write_executed", "already applied": "write_replayed"}.get(
                reason, "write_denied"
            )
            self._audit(db, run_id, event, reason)
        return ExecutionResult(executed=reason in ("ok", "already applied"), reason=reason)

    def _check_and_consume(
        self, db: sqlite3.Connection, run_id: str, action: ProposedAction
    ) -> str:
        run = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run is None:
            return "run unknown"
        if run["status"] == "cancelled":
            return "run cancelled"
        if run["status"] != "awaiting_approval":
            return "run not awaiting approval"
        row = db.execute("SELECT * FROM approvals WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return "no approval"
        if row["fingerprint"] != action.fingerprint():
            return "action or scope differs from approval"
        status = row["status"]
        if status == "consumed":
            # Crash replay: the write was applied but the checkpoint was not saved.
            applied = db.execute(
                "SELECT 1 FROM applied_writes WHERE idempotency_key=? AND run_id=? "
                "AND action=? AND scope=?",
                (row["idempotency_key"], run_id, action.action, action.scope),
            ).fetchone()
            return "already applied" if applied else "approval already consumed"
        if status != "granted":
            return f"approval not granted ({status})"
        if datetime.fromisoformat(row["expires_at"]) <= self._now():
            return "approval expired"
        claimed = db.execute(
            "UPDATE approvals SET status='consumed', consumed_at=? "
            "WHERE approval_id=? AND status='granted'",
            (self._now().isoformat(), row["approval_id"]),
        )
        if claimed.rowcount != 1:
            return "approval already consumed"
        try:
            db.execute(
                "INSERT INTO applied_writes VALUES (?,?,?,?,?)",
                (row["idempotency_key"], run_id, action.action, action.scope,
                 self._now().isoformat()),
            )
        except sqlite3.IntegrityError:
            return "idempotency key already applied"
        db.execute(
            "UPDATE service_state SET version=? WHERE target=?", (GOOD_VERSION, action.scope)
        )
        return "ok"

    # approvals: human side -------------------------------------------------
    def _check_human(self, principal: Principal) -> None:
        if principal.kind != "human" or principal.id not in self._approvers:
            raise ApprovalError("principal is not an eligible human approver")

    def decide(
        self,
        run_id: str,
        principal: Principal,
        fingerprint: str,
        scope: str,
        approve: bool,
        ttl_seconds: int = 300,
    ) -> None:
        """Grant or reject. Human approvers only; exact fingerprint and scope must match."""
        self._check_human(principal)
        if not 0 < ttl_seconds <= MAX_APPROVAL_TTL_SECONDS:
            raise ApprovalError("ttl outside allowed bounds")
        with self._tx() as db:
            row = db.execute("SELECT * FROM approvals WHERE run_id=?", (run_id,)).fetchone()
            problem = None
            if row is None:
                problem = "no approval request for run"
            elif row["fingerprint"] != fingerprint or row["scope"] != scope:
                problem = "fingerprint or scope does not match the request"
            elif row["status"] != "pending":
                problem = f"request already decided ({row['status']})"
            else:
                run = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
                if run is None or run["status"] != "awaiting_approval":
                    problem = "run is not awaiting approval"
            if problem is not None:
                self._audit(db, run_id, "decision_refused", problem)
            else:
                now = self._now()
                db.execute(
                    "UPDATE approvals SET status=?, approver=?, decided_at=?, expires_at=? "
                    "WHERE run_id=? AND status='pending'",
                    ("granted" if approve else "rejected", principal.id, now.isoformat(),
                     (now + timedelta(seconds=ttl_seconds)).isoformat(), run_id),
                )
                self._audit(
                    db, run_id, "approval_granted" if approve else "approval_rejected",
                    principal.id,
                )
        if problem is not None:
            raise ApprovalError(problem)

    def pending_request(self, run_id: str) -> tuple[str, str, str] | None:
        """(action, scope, fingerprint) of the run's request, for display to a human."""
        with self._tx() as db:
            row = db.execute(
                "SELECT action, scope, fingerprint FROM approvals WHERE run_id=?", (run_id,)
            ).fetchone()
        return None if row is None else (row["action"], row["scope"], row["fingerprint"])


class AgentPort:
    """The only store surface the workflow nodes receive. No grant, no reject."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def request_approval(self, run_id: str, action: ProposedAction) -> str:
        return self._store.request_approval(run_id, action)

    def execute_approved(self, run_id: str, action: ProposedAction) -> ExecutionResult:
        return self._store.execute_approved(run_id, action)

    def set_run_status(self, run_id: str, status: str, detail: str = "") -> None:
        self._store.set_run_status(run_id, status, detail)

    def run_status(self, run_id: str) -> str | None:
        return self._store.run_status(run_id)

    def record_audit(self, run_id: str, event: str, detail: str = "") -> None:
        self._store.record_audit(run_id, event, detail)

    def service_version(self) -> str:
        return self._store.service_version()
