"""Real process restarts: every CLI call is a new Python process on the same files."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fdai_workflows.graph import Deps, Workflow, open_checkpointer
from fdai_workflows.store import Store


def run(db: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-m", "fdai_workflows.cli", "--db", str(db), *args],
        capture_output=True, text=True, check=False, timeout=60,
    )


def out(db: Path, *args: str) -> dict[str, object]:
    proc = run(db, *args)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)  # type: ignore[no-any-return]


def start_in_process(db: Path) -> None:
    """Start r1 without spawning a process: each graph process costs seconds of imports."""
    saver = open_checkpointer(db)
    try:
        assert Workflow(Deps(store=Store(db)), saver).start("r1") == "awaiting_approval"
    finally:
        saver.conn.close()


def fingerprint(db: Path, run: str = "r1") -> str:
    return str(out(db, "show", run)["fingerprint"])


def test_full_flow_across_separate_processes(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    assert out(db, "start", "r1") == {"status": "awaiting_approval"}
    shown = out(db, "show", "r1")
    assert (shown["action"], shown["scope"]) == ("rollback_deployment", "synthetic-checkout-api")
    fp = str(shown["fingerprint"])
    approved = out(db, "approve", "r1", "--approver", "test-approver-a", "--fingerprint", fp)
    assert approved == {
        "approval": "granted", "action": "rollback_deployment", "scope": "synthetic-checkout-api"
    }
    assert out(db, "resume", "r1") == {"status": "completed"}
    report = out(db, "report", "r1")
    assert report["status"] == "completed"
    assert report["execution"] == {"executed": True, "reason": "ok"}


def test_unlisted_approver_is_refused_and_nothing_runs(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    start_in_process(db)
    proc = run(db, "approve", "r1", "--approver", "somebody-else", "--fingerprint", fingerprint(db))
    assert proc.returncode == 2
    assert "eligible human approver" in proc.stderr
    assert out(db, "status", "r1") == {"status": "awaiting_approval"}


def test_cancel_via_cli_stops_the_action(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    start_in_process(db)
    fp = fingerprint(db)
    assert out(db, "cancel", "r1") == {"status": "cancelled"}
    proc = run(db, "approve", "r1", "--approver", "test-approver-a", "--fingerprint", fp)
    assert proc.returncode == 2
    assert out(db, "status", "r1") == {"status": "cancelled"}


def test_wrong_or_missing_fingerprint_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    start_in_process(db)
    wrong = run(db, "approve", "r1", "--approver", "test-approver-a", "--fingerprint", "0" * 64)
    assert wrong.returncode == 2
    assert "does not match" in wrong.stderr
    missing = run(db, "approve", "r1", "--approver", "test-approver-a")
    assert missing.returncode != 0
    assert out(db, "status", "r1") == {"status": "awaiting_approval"}
