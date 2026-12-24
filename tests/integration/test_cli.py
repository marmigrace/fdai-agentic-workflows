"""Real process restarts: every CLI call is a new Python process on the same files."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def run(db: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-m", "fdai_workflows.cli", "--db", str(db), *args],
        capture_output=True, text=True, check=False, timeout=60,
    )


def out(db: Path, *args: str) -> dict[str, object]:
    proc = run(db, *args)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)  # type: ignore[no-any-return]


def test_full_flow_across_separate_processes(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    assert out(db, "start", "r1") == {"status": "awaiting_approval"}
    assert out(db, "resume", "r1") == {"status": "awaiting_approval"}
    assert out(db, "approve", "r1", "--approver", "test-approver-a") == {"approval": "granted"}
    assert out(db, "resume", "r1") == {"status": "completed"}
    report = out(db, "report", "r1")
    assert report["status"] == "completed"
    assert report["execution"] == {"executed": True, "reason": "ok"}
    assert out(db, "resume", "r1") == {"status": "completed"}  # replay is a no-op


def test_unlisted_approver_is_refused_and_nothing_runs(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    out(db, "start", "r1")
    proc = run(db, "approve", "r1", "--approver", "somebody-else")
    assert proc.returncode == 2
    assert "eligible human approver" in proc.stderr
    assert out(db, "resume", "r1") == {"status": "awaiting_approval"}


def test_cancel_via_cli_stops_the_action(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    out(db, "start", "r1")
    assert out(db, "cancel", "r1") == {"status": "cancelled"}
    proc = run(db, "approve", "r1", "--approver", "test-approver-a")
    assert proc.returncode == 2
    assert out(db, "report", "r1")["execution"] is None
