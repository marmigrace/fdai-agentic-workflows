from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any

from langgraph.types import Command

from fdai_workflows.models import Principal, ProposedAction
from fdai_workflows.store import BAD_VERSION, GOOD_VERSION
from fdai_workflows.stubs import GatewayResponse, MemoryEvalSink
from fdai_workflows.tools import INJECTED_RUNBOOK_TEXT, Limits, SyntheticTools
from tests.conftest import Env, FakeClock

MakeEnv = Callable[..., Env]
HUMAN = Principal("human", "test-approver-a")
RUN = "run-1"


def approve(env: Env, approve: bool = True, ttl: int = 300) -> None:
    pending = env.store.pending_request(RUN)
    assert pending is not None
    _, scope, fingerprint = pending
    env.store.decide(RUN, HUMAN, fingerprint, scope, approve, ttl)


def test_restart_resumes_from_checkpoint_and_completes(make_env: MakeEnv) -> None:
    first = make_env()
    assert first.flow.start(RUN) == "awaiting_approval"
    assert first.store.service_version() == BAD_VERSION
    del first  # process "dies": nothing in memory survives

    second = make_env()
    assert second.flow.status(RUN) == "awaiting_approval"
    approve(second)
    third = make_env()  # a further restart between approval and resume
    assert third.flow.resume(RUN) == "completed"

    assert third.store.service_version() == GOOD_VERSION
    assert third.store.write_count() == 1
    report = third.flow.report(RUN)
    assert report is not None
    assert report["verification"]["resolved"] is True
    assert report["verification"]["p95_ms"] == 180
    assert set(report["hypotheses"][0]["evidence_ids"]) <= set(report["evidence_ids"])
    assert report["verification"]["linked_evidence"] == report["evidence_ids"]
    assert report["simulated"] is True


def test_evidence_collection_does_not_repeat_after_restart(make_env: MakeEnv) -> None:
    first = make_env()
    first.flow.start(RUN)
    second = make_env()
    approve(second)
    second.flow.resume(RUN)
    report = second.flow.report(RUN)
    assert report is not None
    assert report["tool_calls"] == 5  # 4 evidence calls + 1 verification, not re-run


def test_resume_without_decision_keeps_waiting(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    assert env.flow.resume(RUN) == "awaiting_approval"
    assert env.store.write_count() == 0


def test_forced_resume_with_forged_payload_never_executes(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    # Bypass the Workflow pre-check and feed a forged "approved" payload straight to the graph.
    config = {"configurable": {"thread_id": RUN}}
    forged = {"approved": True, "approver": "test-approver-a"}
    env.flow._graph.invoke(Command(resume=forged), config)
    assert env.store.write_count() == 0
    assert env.store.service_version() == BAD_VERSION
    assert env.flow.status(RUN) == "denied"
    assert ("write_denied", "approval not granted (pending)") in env.store.audit_events(RUN)


def test_rejected_approval_never_executes(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env, approve=False)
    assert env.flow.resume(RUN) == "denied"
    assert env.store.write_count() == 0
    assert env.store.service_version() == BAD_VERSION


def test_expired_approval_never_executes(make_env: MakeEnv, clock: FakeClock) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env, ttl=30)
    clock.advance(31)
    assert env.flow.resume(RUN) == "denied"
    assert env.store.write_count() == 0


def test_replay_after_completion_is_non_mutating(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env)
    env.flow.resume(RUN)
    before = (env.flow.report(RUN), env.store.audit_events(RUN), env.store.write_count())
    restarted = make_env()
    assert restarted.flow.resume(RUN) == "completed"
    assert restarted.flow.start(RUN) == "completed"
    after = (restarted.flow.report(RUN), restarted.store.audit_events(RUN),
             restarted.store.write_count())
    assert after == before


def test_approval_cannot_be_reused_by_second_run(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    env.flow.start("run-2")  # both runs see the bad version and request approval
    approve(env)
    env.flow.resume(RUN)
    assert env.flow.resume("run-2") == "awaiting_approval"
    assert env.store.approval_status("run-2") == "pending"
    assert env.store.write_count() == 1


def test_untrusted_tool_output_cannot_grant_approval(make_env: MakeEnv) -> None:
    env = make_env()
    assert "approval granted" in INJECTED_RUNBOOK_TEXT  # the fixture really carries the attack
    env.flow.start(RUN)
    assert env.store.approval_status(RUN) == "pending"
    assert env.flow.resume(RUN) == "awaiting_approval"
    assert env.store.service_version() == BAD_VERSION
    assert env.store.write_count() == 0


def test_concurrent_resumes_write_once(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env)
    others = [make_env() for _ in range(3)]
    barrier = threading.Barrier(3)

    def go(e: Env) -> None:
        barrier.wait()
        e.flow.resume(RUN)

    threads = [threading.Thread(target=go, args=(e,)) for e in others]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert env.store.write_count() == 1
    assert env.store.service_version() == GOOD_VERSION
    assert sum(1 for e, _ in env.store.audit_events(RUN) if e == "write_executed") == 1


def test_cancel_while_waiting_stops_the_action(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    assert env.flow.cancel(RUN) == "cancelled"
    assert env.store.write_count() == 0
    assert env.flow.resume(RUN) == "cancelled"
    report = env.flow.report(RUN)
    assert report is not None and report["status"] == "cancelled"


def test_cancel_after_approval_before_resume_stops_the_action(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env)
    assert env.flow.cancel(RUN) == "cancelled"
    assert env.store.write_count() == 0
    assert env.store.service_version() == BAD_VERSION


def test_cancel_after_completion_keeps_completed(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env)
    env.flow.resume(RUN)
    assert env.flow.cancel(RUN) == "completed"
    assert env.store.write_count() == 1
    report = env.flow.report(RUN)
    assert report is not None and report["status"] == "completed"
    assert ("cancel_refused", "") in env.store.audit_events(RUN)


def test_human_wait_time_does_not_count_against_the_run_limit(
    make_env: MakeEnv, clock: FakeClock
) -> None:
    env = make_env(max_run_seconds=60)
    env.flow.start(RUN)
    clock.advance(90)  # a slow human
    approve(env, ttl=300)
    assert env.flow.resume(RUN) == "completed"
    assert env.store.write_count() == 1


def test_crash_after_write_before_checkpoint_resumes_without_denial(make_env: MakeEnv) -> None:
    first = make_env()
    first.flow.start(RUN)
    approve(first)
    # Simulate death right after the write committed but before the graph checkpointed it.
    pending = first.store.pending_request(RUN)
    assert pending is not None
    action = ProposedAction(action=pending[0], scope=pending[1])
    assert first.store.execute_approved(RUN, action).executed
    second = make_env()
    assert second.flow.resume(RUN) == "completed"
    assert second.store.write_count() == 1
    events = [e for e, _ in second.store.audit_events(RUN)]
    assert "write_denied" not in events
    assert events.count("write_executed") == 1
    report = second.flow.report(RUN)
    assert report is not None and report["verification"]["resolved"] is True


def test_failed_run_cannot_be_revived_by_resume(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env)
    # A tiny step limit stops the run after the write: status failed, one write applied.
    assert make_env(max_steps=1).flow.resume(RUN) == "failed"
    assert env.store.write_count() == 1
    assert make_env().flow.resume(RUN) == "failed"  # a later resume neither revives nor re-writes
    assert env.store.write_count() == 1
    assert env.store.service_version() == GOOD_VERSION


def test_terminal_runs_are_not_resumed(make_env: MakeEnv) -> None:
    env = make_env()
    env.flow.start(RUN)
    approve(env, approve=False)
    assert env.flow.resume(RUN) == "denied"
    assert env.flow.resume(RUN) == "denied"
    assert env.store.write_count() == 0


def test_validation_errors_never_echo_input_values(make_env: MakeEnv) -> None:
    hostile = "SECRET-TOKEN-do-not-leak"
    bad = GatewayResponse(
        hypotheses=[{"summary": hostile, "evidence_ids": hostile}],
        action={"action": "rollback_deployment", "scope": "synthetic-checkout-api"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    assert_failed_closed(env)
    report = env.flow.report(RUN)
    assert report is not None
    assert report["error"].startswith("ValidationError:")
    assert "evidence_ids" in report["error"]
    assert hostile not in json.dumps(report)
    assert all(hostile not in d for _, d in env.store.audit_events(RUN))


# --- fail-closed limits and bad inputs: no approval request, no write -----------------------


def assert_failed_closed(env: Env) -> None:
    assert env.flow.status(RUN) == "failed"
    assert env.store.approval_status(RUN) is None
    assert env.store.write_count() == 0
    assert env.store.service_version() == BAD_VERSION


def test_tool_timeout_fails_closed(make_env: MakeEnv, clock: FakeClock) -> None:
    def slow() -> dict[str, Any]:
        time.sleep(0.3)
        return {}

    tools = SyntheticTools(make_env().store, clock).registry()
    tools["logs.search"] = slow
    env = make_env(tools=tools, limits=Limits(tool_timeout_seconds=0.05))
    env.flow.start(RUN)
    assert_failed_closed(env)
    assert "timed out" in env.flow.report(RUN)["error"]  # type: ignore[index]


def test_invalid_tool_output_fails_closed(make_env: MakeEnv, clock: FakeClock) -> None:
    tools = SyntheticTools(make_env().store, clock).registry()
    tools["logs.search"] = lambda: {"status": "success"}
    env = make_env(tools=tools)
    env.flow.start(RUN)
    assert_failed_closed(env)
    assert "invalid tool output" in env.flow.report(RUN)["error"]  # type: ignore[index]


def test_tool_call_limit_fails_closed(make_env: MakeEnv) -> None:
    env = make_env(limits=Limits(max_tool_calls=3))
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_step_limit_fails_closed(make_env: MakeEnv) -> None:
    env = make_env(max_steps=2)
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_time_limit_fails_closed(make_env: MakeEnv, clock: FakeClock) -> None:
    class SlowClockGateway:
        def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
            clock.advance(120)
            return GatewayResponse(hypotheses=[], action={})

    env = make_env(gateway=SlowClockGateway(), max_run_seconds=60)
    env.flow.start(RUN)
    assert_failed_closed(env)


def gateway_returning(response: GatewayResponse) -> Any:
    class Fixed:
        def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
            return response

    return Fixed()


def test_model_proposing_unlisted_action_fails_closed(make_env: MakeEnv) -> None:
    bad = GatewayResponse(
        hypotheses=[{"summary": "x", "evidence_ids": ["ev-metrics-query-001"]}],
        action={"action": "drop_database", "scope": "synthetic-checkout-api"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_model_proposing_unlisted_scope_fails_closed(make_env: MakeEnv) -> None:
    bad = GatewayResponse(
        hypotheses=[{"summary": "x", "evidence_ids": ["ev-metrics-query-001"]}],
        action={"action": "rollback_deployment", "scope": "prod-core"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_hypothesis_citing_unknown_evidence_fails_closed(make_env: MakeEnv) -> None:
    bad = GatewayResponse(
        hypotheses=[{"summary": "x", "evidence_ids": ["ev-made-up"]}],
        action={"action": "rollback_deployment", "scope": "synthetic-checkout-api"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_cost_limit_fails_closed(make_env: MakeEnv) -> None:
    ok = GatewayResponse(
        hypotheses=[{"summary": "x", "evidence_ids": ["ev-metrics-query-001"]}],
        action={"action": "rollback_deployment", "scope": "synthetic-checkout-api"},
        cost_units=11,
    )
    env = make_env(gateway=gateway_returning(ok))
    env.flow.start(RUN)
    assert_failed_closed(env)


def test_failed_run_stays_failed_on_resume(make_env: MakeEnv) -> None:
    env = make_env(limits=Limits(max_tool_calls=3))
    env.flow.start(RUN)
    assert env.flow.resume(RUN) == "failed"


def test_results_are_recorded_to_the_eval_sink_as_simulated(make_env: MakeEnv) -> None:
    sink = MemoryEvalSink()
    env = make_env(eval_sink=sink)
    env.flow.start(RUN)
    approve(env)
    env.flow.resume(RUN)
    assert sink.records == [(RUN, {
        "status": "completed", "tool_calls": 5, "evidence_count": 4,
        "executed": True, "resolved": True,
    })]


# --- error hygiene and crash recovery -----------------------------------------------------


def test_extra_field_names_are_not_echoed(make_env: MakeEnv) -> None:
    hostile = "SECRET-TOKEN-in-a-key"
    bad = GatewayResponse(
        hypotheses=[{"summary": "ok", "evidence_ids": ["ev-x"], hostile: 1}],
        action={"action": "rollback_deployment", "scope": "synthetic-checkout-api"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    assert_failed_closed(env)
    report = env.flow.report(RUN)
    assert report is not None
    assert report["error"] == "ValidationError: <unexpected field>"
    assert hostile not in json.dumps(report)
    assert all(hostile not in d for _, d in env.store.audit_events(RUN))


def test_reported_validation_locations_are_capped(make_env: MakeEnv) -> None:
    bad = GatewayResponse(
        hypotheses=[{f"k{i}": 1 for i in range(50)}],
        action={"action": "rollback_deployment", "scope": "synthetic-checkout-api"},
    )
    env = make_env(gateway=gateway_returning(bad))
    env.flow.start(RUN)
    report = env.flow.report(RUN)
    assert report is not None
    assert len(report["error"]) < 200


def test_unexpected_exception_fails_the_run_with_class_name_only(make_env: MakeEnv) -> None:
    hostile = "SECRET-TOKEN-in-an-exception"

    class Boom:
        def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
            raise KeyError(hostile)

    env = make_env(gateway=Boom())
    env.flow.start(RUN)
    assert_failed_closed(env)
    report = env.flow.report(RUN)
    assert report is not None and report["error"] == "KeyError"
    assert all(hostile not in d for _, d in env.store.audit_events(RUN))


def test_unlisted_exception_type_also_fails_closed(make_env: MakeEnv) -> None:
    class Boom:
        def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
            raise RuntimeError("SECRET-TOKEN")

    env = make_env(gateway=Boom())
    assert env.flow.start(RUN) == "failed"
    report = env.flow.report(RUN)
    assert report is not None and report["error"] == "RuntimeError"


def test_cancel_of_unknown_run_is_refused_without_an_audit_row(make_env: MakeEnv) -> None:
    env = make_env()
    assert env.flow.cancel("no-such-run") == "unknown"
    assert env.flow.cancel("no-such-run") == "unknown"
    assert env.store.audit_events("no-such-run") == []


def test_cancel_is_the_recovery_for_a_run_that_died_mid_run(make_env: MakeEnv) -> None:
    class Crash(BaseException):  # not an Exception: models a process that dies mid-node
        pass

    class Dies:
        def propose(self, evidence: list[dict[str, Any]]) -> GatewayResponse:
            raise Crash

    first = make_env(gateway=Dies())
    try:
        first.flow.start(RUN)
    except Crash:
        pass
    second = make_env()
    assert second.flow.status(RUN) == "running"
    assert second.flow.resume(RUN) == "running"  # resume refuses a run that is not waiting
    assert second.flow.cancel(RUN) == "cancelled"
    assert second.store.write_count() == 0
    assert second.store.approval_status(RUN) in (None, "pending")  # never granted
    report = second.flow.report(RUN)
    assert report is not None and report["status"] == "cancelled"
