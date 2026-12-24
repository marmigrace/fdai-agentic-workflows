"""The per-run file lock must serialise start, resume and cancel (threads and processes).

Each test holds one caller inside the critical section, starts a second caller, and checks
that the second one cannot get in until the first leaves. Without the lock they overlap.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fdai_workflows.models import Principal
from fdai_workflows.store import Store
from fdai_workflows.stubs import GatewayResponse, StubGateway
from fdai_workflows.tools import Limits, SyntheticTools
from tests.conftest import Env, FakeClock

MakeEnv = Callable[..., Env]
RUN = "run-1"
WAIT = 0.5  # how long a blocked caller is watched before it counts as blocked


class GatedGateway:
    """Counts entries and holds the first caller inside until released."""

    def __init__(self) -> None:
        self.entered = 0
        self.inside = threading.Event()
        self.release = threading.Event()
        self._real = StubGateway()

    def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
        self.entered += 1
        if self.entered == 1:
            self.inside.set()
            assert self.release.wait(10)
        return self._real.propose(evidence)


def run_thread(fn: Callable[[], object]) -> threading.Thread:
    t = threading.Thread(target=fn)
    t.start()
    return t


def test_two_starts_of_one_run_execute_once(make_env: MakeEnv) -> None:
    gate = GatedGateway()
    first, second = make_env(gateway=gate), make_env(gateway=gate)
    a = run_thread(lambda: first.flow.start(RUN))
    assert gate.inside.wait(10)
    b = run_thread(lambda: second.flow.start(RUN))
    b.join(WAIT)
    assert b.is_alive()  # blocked on the lock, not running the graph
    assert gate.entered == 1
    gate.release.set()
    a.join(10)
    b.join(10)
    events = [e for e, _ in first.store.audit_events(RUN)]
    assert gate.entered == 1
    assert events.count("run_started") == 1
    assert first.flow.status(RUN) == "awaiting_approval"


def test_cancel_racing_start_ends_in_one_consistent_state(make_env: MakeEnv) -> None:
    gate = GatedGateway()
    starter, canceller = make_env(gateway=gate), make_env()
    a = run_thread(lambda: starter.flow.start(RUN))
    assert gate.inside.wait(10)
    b = run_thread(lambda: canceller.flow.cancel(RUN))
    b.join(WAIT)
    assert b.is_alive()  # cancel waits for start to leave the critical section
    gate.release.set()
    a.join(10)
    b.join(10)
    assert starter.flow.status(RUN) == "cancelled"
    assert starter.store.write_count() == 0
    report = starter.flow.report(RUN)
    assert report is not None and report["status"] == "cancelled"
    events = [e for e, _ in starter.store.audit_events(RUN)]
    assert events.count("run_started") == 1
    assert events.count("cancelled") == 1


def test_two_resumes_of_one_run_execute_once(make_env: MakeEnv, clock: FakeClock) -> None:
    entered: list[str] = []
    inside, release = threading.Event(), threading.Event()
    armed = threading.Event()
    first = make_env()
    registry = SyntheticTools(first.store, clock).registry()
    real_metrics = registry["metrics.query"]

    def gated_metrics() -> dict[str, Any]:
        if armed.is_set():  # only the verification call after the write
            entered.append("verify")
            if len(entered) == 1:
                inside.set()
                assert release.wait(10)
        return real_metrics()

    registry["metrics.query"] = gated_metrics
    one = make_env(tools=registry, limits=Limits(tool_timeout_seconds=10))
    two = make_env(tools=registry, limits=Limits(tool_timeout_seconds=10))
    one.flow.start(RUN)
    pending = one.store.pending_request(RUN)
    assert pending is not None
    one.store.decide(RUN, Principal("human", "test-approver-a"), pending[2], pending[1], True)
    armed.set()
    a = run_thread(lambda: one.flow.resume(RUN))
    assert inside.wait(10)
    b = run_thread(lambda: two.flow.resume(RUN))
    b.join(WAIT)
    assert b.is_alive()
    assert entered == ["verify"]
    release.set()
    a.join(10)
    b.join(10)
    events = [e for e, _ in one.store.audit_events(RUN)]
    assert entered == ["verify"]
    assert events.count("write_executed") == 1
    assert "write_replayed" not in events
    assert one.store.write_count() == 1
    assert one.flow.status(RUN) == "completed"


def test_lock_excludes_another_process(tmp_path: Path) -> None:
    db = tmp_path / "w.db"
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from fdai_workflows.store import Store\n"
        "s = Store(Path(sys.argv[1]))\n"
        "with s.run_lock('r1'):\n"
        "    print('held', flush=True)\n"
        "    sys.stdin.readline()\n"
    )
    child = subprocess.Popen(  # noqa: S603
        [sys.executable, "-I", "-c", code, str(db)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert child.stdout is not None and child.stdin is not None
        assert child.stdout.readline().strip() == "held"
        got = threading.Event()

        def take() -> None:
            with Store(db).run_lock("r1"):
                got.set()

        t = run_thread(take)
        assert not got.wait(WAIT)  # the child still holds the lock
        child.stdin.write("\n")
        child.stdin.flush()
        assert got.wait(10)
        t.join(10)
    finally:
        child.kill()
        child.wait()
