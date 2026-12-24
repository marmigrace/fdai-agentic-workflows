"""Local CLI. Each call is a fresh process, so the checkpoint store carries all state.

The approver id is a test-only label checked against a fixed list. It is not
authentication. See docs/threat-model/README.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .graph import Deps, Workflow, open_checkpointer
from .models import Principal
from .store import ApprovalError, Store


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fdai-workflow", description=__doc__)
    p.add_argument("--db", type=Path, default=Path(".fdai/workflow.db"))
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("start", "status", "show", "resume", "cancel", "report"):
        sub.add_parser(name).add_argument("run_id")
    for name in ("approve", "reject"):
        c = sub.add_parser(name)
        c.add_argument("run_id")
        c.add_argument("--approver", required=True)
        c.add_argument("--fingerprint", required=True, help="copy from the `show` output")
        c.add_argument("--ttl", type=int, default=300, help="approval lifetime in seconds")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(args.db)
    saver = open_checkpointer(args.db)
    flow = Workflow(Deps(store=store), saver)
    try:
        out: object
        if args.command == "start":
            out = {"status": flow.start(args.run_id)}
        elif args.command == "status":
            out = {"status": flow.status(args.run_id)}
        elif args.command == "show":
            shown = store.pending_request(args.run_id)
            out = None if shown is None else dict(
                zip(("action", "scope", "fingerprint"), shown, strict=True)
            )
        elif args.command == "resume":
            out = {"status": flow.resume(args.run_id)}
        elif args.command == "cancel":
            out = {"status": flow.cancel(args.run_id)}
        elif args.command == "report":
            out = flow.report(args.run_id)
        else:
            request = store.pending_request(args.run_id)
            if request is None:
                raise ApprovalError("no approval request for run")
            action, scope, _ = request
            store.decide(
                args.run_id, Principal("human", args.approver), args.fingerprint, scope,
                approve=args.command == "approve", ttl_seconds=args.ttl,
            )
            out = {
                "approval": store.approval_status(args.run_id),
                "action": action,
                "scope": scope,
            }
    except ApprovalError as exc:
        print(json.dumps({"refused": str(exc)}), file=sys.stderr)
        return 2
    finally:
        saver.conn.close()
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
