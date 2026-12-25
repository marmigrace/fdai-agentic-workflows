from __future__ import annotations

import threading

import pytest

from fdai_workflows.models import Principal, ProposedAction
from fdai_workflows.store import (
    BAD_VERSION,
    GOOD_VERSION,
    AgentPort,
    ApprovalError,
    Store,
)
from tests.conftest import FakeClock

ACTION = ProposedAction(action="rollback_deployment", scope="synthetic-checkout-api")
HUMAN = Principal("human", "test-approver-a")


def requested(store: Store, run_id: str = "r1") -> None:
    store.create_run(run_id)
    store.request_approval(run_id, ACTION)
    store.set_run_status(run_id, "awaiting_approval")


def grant(store: Store, run_id: str = "r1", ttl: int = 300, approve: bool = True) -> None:
    store.decide(run_id, HUMAN, ACTION.fingerprint(), ACTION.scope, approve, ttl)


def test_valid_approval_executes_once_and_changes_mock_state(store: Store) -> None:
    requested(store)
    grant(store)
    result = store.execute_approved("r1", ACTION)
    assert result.executed
    assert store.service_version() == GOOD_VERSION
    assert store.write_count() == 1


def test_no_request_never_executes(store: Store) -> None:
    store.create_run("r1")
    assert not store.execute_approved("r1", ACTION).executed
    assert store.service_version() == BAD_VERSION


def test_pending_request_never_executes(store: Store) -> None:
    requested(store)
    result = store.execute_approved("r1", ACTION)
    assert not result.executed
    assert store.service_version() == BAD_VERSION


def test_rejected_request_never_executes(store: Store) -> None:
    requested(store)
    grant(store, approve=False)
    assert not store.execute_approved("r1", ACTION).executed
    assert store.write_count() == 0


def test_expired_approval_never_executes(store: Store, clock: FakeClock) -> None:
    requested(store)
    grant(store, ttl=60)
    clock.advance(60)
    result = store.execute_approved("r1", ACTION)
    assert not result.executed
    assert result.reason == "approval expired"
    assert store.service_version() == BAD_VERSION


def test_approval_valid_until_expiry_boundary(store: Store, clock: FakeClock) -> None:
    requested(store)
    grant(store, ttl=60)
    clock.advance(59)
    assert store.execute_approved("r1", ACTION).executed


def test_replay_after_crash_reports_already_applied_without_a_second_write(
    store: Store,
) -> None:
    requested(store)
    grant(store)
    assert store.execute_approved("r1", ACTION).executed
    again = store.execute_approved("r1", ACTION)  # e.g. checkpoint lost, node re-runs
    assert again.executed
    assert again.reason == "already applied"
    assert store.write_count() == 1
    events = [e for e, _ in store.audit_events("r1")]
    assert "write_replayed" in events
    assert "write_denied" not in events


def test_consumed_approval_is_refused_once_run_is_finished(store: Store) -> None:
    requested(store)
    grant(store)
    store.execute_approved("r1", ACTION)
    store.set_run_status("r1", "completed")
    again = store.execute_approved("r1", ACTION)
    assert not again.executed
    assert again.reason == "run not awaiting approval"
    assert store.write_count() == 1


def test_already_applied_needs_the_same_action_and_scope(store: Store) -> None:
    requested(store)
    grant(store)
    store.execute_approved("r1", ACTION)
    other = ProposedAction(action="rollback_deployment", scope="other-service")
    assert not store.execute_approved("r1", other).executed


@pytest.mark.parametrize("status", ["running", "failed", "denied", "completed"])
def test_execution_and_decision_need_a_run_awaiting_approval(store: Store, status: str) -> None:
    requested(store)
    grant(store)
    store.set_run_status("r1", status)  # terminal statuses are final, "running" is not awaiting
    assert not store.execute_approved("r1", ACTION).executed
    assert store.write_count() == 0
    store.create_run("r2")
    store.request_approval("r2", ACTION)  # status stays "running"
    with pytest.raises(ApprovalError, match="not awaiting"):
        store.decide("r2", HUMAN, ACTION.fingerprint(), ACTION.scope, True)


@pytest.mark.parametrize("final", ["completed", "failed", "denied", "cancelled"])
def test_terminal_statuses_are_final(store: Store, final: str) -> None:
    store.create_run("r1")
    store.set_run_status("r1", final)
    for status in ("running", "awaiting_approval", "completed", "failed"):
        store.set_run_status("r1", status)
    assert store.run_status("r1") == final


@pytest.mark.parametrize("final", ["completed", "failed", "denied"])
def test_cancel_after_terminal_state_is_refused_and_audited(store: Store, final: str) -> None:
    store.create_run("r1")
    store.set_run_status("r1", final)
    assert store.cancel("r1") is False
    assert store.run_status("r1") == final
    assert ("cancel_refused", "") in store.audit_events("r1")


def test_altered_action_or_scope_is_refused(store: Store) -> None:
    requested(store)
    grant(store)
    other_scope = ProposedAction(action="rollback_deployment", scope="other-service")
    other_action = ProposedAction(action="delete_everything", scope=ACTION.scope)
    assert not store.execute_approved("r1", other_scope).executed
    assert not store.execute_approved("r1", other_action).executed
    assert store.write_count() == 0
    assert store.execute_approved("r1", ACTION).executed  # untouched approval still valid


def test_approval_for_one_run_cannot_be_used_by_another(store: Store) -> None:
    requested(store, "r1")
    store.create_run("r2")
    grant(store, "r1")
    assert not store.execute_approved("r2", ACTION).executed
    assert store.write_count() == 0


@pytest.mark.parametrize(
    "principal",
    [
        Principal("agent", "test-approver-a"),
        Principal("tool", "test-approver-a"),
        Principal("human", "not-listed"),
    ],
)
def test_only_listed_humans_can_decide(store: Store, principal: Principal) -> None:
    requested(store)
    with pytest.raises(ApprovalError):
        store.decide("r1", principal, ACTION.fingerprint(), ACTION.scope, True)
    assert store.approval_status("r1") == "pending"
    assert not store.execute_approved("r1", ACTION).executed


def test_agent_port_has_no_decision_surface(store: Store) -> None:
    port = AgentPort(store)
    assert not hasattr(port, "decide")
    assert not hasattr(port, "grant")


def test_decision_must_match_scope_and_fingerprint(store: Store) -> None:
    requested(store)
    with pytest.raises(ApprovalError):
        store.decide("r1", HUMAN, ACTION.fingerprint(), "other-service", True)
    with pytest.raises(ApprovalError):
        store.decide("r1", HUMAN, "0" * 64, ACTION.scope, True)
    assert store.approval_status("r1") == "pending"


@pytest.mark.parametrize("ttl", [0, -5, 901])
def test_ttl_must_be_bounded(store: Store, ttl: int) -> None:
    requested(store)
    with pytest.raises(ApprovalError):
        grant(store, ttl=ttl)


def test_decision_cannot_be_changed_or_repeated(store: Store) -> None:
    requested(store)
    grant(store)
    with pytest.raises(ApprovalError):
        grant(store, approve=False)


def test_decision_without_request_is_refused(store: Store) -> None:
    store.create_run("r1")
    with pytest.raises(ApprovalError):
        grant(store)


def test_request_must_be_on_code_side_allow_list(store: Store) -> None:
    store.create_run("r1")
    with pytest.raises(ApprovalError):
        store.request_approval("r1", ProposedAction(action="drop_database", scope=ACTION.scope))
    with pytest.raises(ApprovalError):
        store.request_approval("r1", ProposedAction(action=ACTION.action, scope="prod-core"))


def test_request_is_idempotent_per_run(store: Store) -> None:
    store.create_run("r1")
    assert store.request_approval("r1", ACTION) == store.request_approval("r1", ACTION)


def test_cancelled_run_blocks_decision_and_execution(store: Store) -> None:
    requested(store)
    grant(store)
    store.cancel("r1")
    assert not store.execute_approved("r1", ACTION).executed
    store.set_run_status("r1", "running")
    assert store.run_status("r1") == "cancelled"
    assert store.write_count() == 0


def test_cancel_before_decision_refuses_decision(store: Store) -> None:
    requested(store)
    store.cancel("r1")
    with pytest.raises(ApprovalError):
        grant(store)


def test_concurrent_duplicate_executions_write_once(store: Store, db, clock) -> None:  # type: ignore[no-untyped-def]
    requested(store)
    grant(store)
    results = []
    barrier = threading.Barrier(8)

    def attempt() -> None:
        local = Store(db, clock=clock)
        barrier.wait()
        results.append(local.execute_approved("r1", ACTION).reason)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1  # exactly one attempt applied the write
    assert results.count("already applied") == 7  # the rest only observe it
    assert len(results) == 8
    assert store.write_count() == 1


def test_concurrent_conflicting_decisions_one_wins(store: Store, db, clock) -> None:  # type: ignore[no-untyped-def]
    requested(store)
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def decide(approve: bool) -> None:
        local = Store(db, clock=clock)
        barrier.wait()
        try:
            local.decide("r1", HUMAN, ACTION.fingerprint(), ACTION.scope, approve)
            outcomes.append("won")
        except ApprovalError:
            outcomes.append("lost")

    threads = [threading.Thread(target=decide, args=(a,)) for a in (True, False)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["lost", "won"]


def test_denials_are_audited(store: Store) -> None:
    requested(store)
    store.execute_approved("r1", ACTION)
    assert ("write_denied", "approval not granted (pending)") in store.audit_events("r1")
