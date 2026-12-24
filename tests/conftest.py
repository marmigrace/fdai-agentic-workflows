from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from fdai_workflows.graph import Deps, Workflow, open_checkpointer
from fdai_workflows.store import Store


class FakeClock:
    """Deterministic clock. Never reads the wall clock."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@dataclass
class Env:
    flow: Workflow
    store: Store
    deps: Deps


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "workflow.db"


@pytest.fixture
def store(db: Path, clock: FakeClock) -> Store:
    return Store(db, clock=clock)


@pytest.fixture
def make_env(db: Path, clock: FakeClock) -> Callable[..., Env]:
    """Build a fresh store, checkpointer and workflow on the same files.

    Calling it again simulates a process restart: no in-memory state is shared.
    """
    savers = []

    def build(**overrides: object) -> Env:
        store = Store(db, clock=clock)
        deps = Deps(store=store, clock=clock, **overrides)  # type: ignore[arg-type]
        saver = open_checkpointer(db)
        savers.append(saver)
        return Env(Workflow(deps, saver), store, deps)

    yield build  # type: ignore[misc]
    for saver in savers:
        saver.conn.close()
