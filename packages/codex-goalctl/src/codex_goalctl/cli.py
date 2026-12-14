from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Any

from .appserver import CLIENT_VERSION, RpcConnection, appserver_request, connect_appserver
from .errors import GoalctlError


STATUSES = {
    "active",
    "paused",
    "blocked",
    "budgetLimited",
    "usageLimited",
    "complete",
}
MAX_OBJECTIVE_CHARS = 4000


def require_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GoalctlError(f"app-server returned invalid {label}")
    return value


def require_goal(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    goal = require_object(value, "goal data")
    if not isinstance(goal.get("status"), str) or not isinstance(
        goal.get("objective"), str
    ):
        raise GoalctlError("app-server returned invalid goal data")
    return goal


def require_clear(value: Any) -> dict[str, Any]:
    result = require_object(value, "thread/goal/clear result")
    if not isinstance(result.get("cleared"), bool):
        raise GoalctlError("app-server returned invalid goal-clear data")
    return result


def print_goal(goal: dict[str, Any] | None, as_json: bool) -> int:
    goal = require_goal(goal)
    if as_json:
        print(json.dumps({"goal": goal}, indent=2))
        return 0
    if goal is None:
        print("no goal", file=sys.stderr)
        return 1
    print(f"{goal['status']}\t{goal['objective']}")
    return 0


def read_objective(value: str) -> str:
    if value == "-":
        value = sys.stdin.read().rstrip("\n")
    objective = value.strip()
    if not objective:
        raise GoalctlError("objective is empty")
    if len(objective) > MAX_OBJECTIVE_CHARS:
        raise GoalctlError(f"objective is longer than {MAX_OBJECTIVE_CHARS} characters")
    return objective


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    if parsed > 2**63 - 1:
        raise argparse.ArgumentTypeError("token budget exceeds the app-server's signed 64-bit range")
    return parsed


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def cmd_get(args: argparse.Namespace) -> int:
    result = require_object(
        appserver_request(args, "thread/goal/get", {"threadId": args.thread_id}),
        "thread/goal/get result",
    )
    if "goal" not in result:
        raise GoalctlError("app-server returned no goal field")
    return print_goal(result["goal"], args.json)


def set_goal(
    app: RpcConnection,
    thread_id: str,
    objective: str | None = None,
    status: str | None = None,
    token_budget: int | None = None,
    *,
    set_token_budget: bool = False,
) -> dict[str, Any]:
    params: dict[str, Any] = {"threadId": thread_id}
    if objective is not None:
        params["objective"] = objective
    if status is not None:
        params["status"] = status
    if set_token_budget:
        params["tokenBudget"] = token_budget
    result = require_object(
        app.request("thread/goal/set", params),
        "thread/goal/set result",
    )
    goal = require_goal(result.get("goal"))
    if goal is None:
        raise GoalctlError("app-server returned no goal after update")
    return goal


def cmd_update(args: argparse.Namespace) -> int:
    objective = read_objective(args.objective) if args.objective is not None else None
    if (
        objective is None
        and args.status is None
        and args.token_budget is None
        and not args.clear_token_budget
    ):
        raise GoalctlError("nothing to update")
    app = connect_appserver(args)
    try:
        goal = set_goal(
            app,
            args.thread_id,
            objective=objective,
            status=args.status,
            token_budget=None if args.clear_token_budget else args.token_budget,
            set_token_budget=args.token_budget is not None or args.clear_token_budget,
        )
        return print_goal(goal, args.json)
    finally:
        app.close()


def cmd_replace(args: argparse.Namespace) -> int:
    objective = read_objective(args.objective)
    app = connect_appserver(args)
    outcome = "clear unconfirmed, replacement not sent"
    try:
        cleared = require_clear(app.request("thread/goal/clear", {"threadId": args.thread_id}))
        previous = "previous goal cleared" if cleared["cleared"] else "no previous goal"
        outcome = f"{previous}, replacement unconfirmed"
        goal = set_goal(
            app,
            args.thread_id,
            objective=objective,
            status=args.status or "active",
            token_budget=args.token_budget,
            set_token_budget=args.token_budget is not None,
        )
    except (GoalctlError, OSError) as exc:
        raise GoalctlError(
            f"{outcome}: {exc}. Check with 'codex-goalctl get {args.thread_id} --json' "
            "on the same server before retrying"
        ) from exc
    finally:
        app.close()
    return print_goal(goal, args.json)


def cmd_clear(args: argparse.Namespace) -> int:
    result = require_clear(
        appserver_request(args, "thread/goal/clear", {"threadId": args.thread_id})
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("cleared" if result.get("cleared") else "not cleared")
    return 0


def add_common_options(parser: argparse.ArgumentParser, *, defaults: bool) -> None:
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument(
        "--endpoint",
        default=None if defaults else argparse.SUPPRESS,
        help="use this app-server explicitly (default: prefer unix:// when it holds the thread)",
    )
    transport.add_argument(
        "--standalone",
        action="store_true",
        default=False if defaults else argparse.SUPPRESS,
        help="use a new stdio app-server for persisted state, skipping the shared server",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False if defaults else argparse.SUPPRESS,
        help="print JSON (goal records include counters and effective token budget)",
    )
    parser.add_argument(
        "--timeout",
        type=positive_float,
        default=os.environ.get("CODEX_GOALCTL_TIMEOUT", "20") if defaults else argparse.SUPPRESS,
        help="app-server request timeout in seconds",
    )
    parser.add_argument(
        "--codex-bin",
        default=os.environ.get("CODEX_BIN", "codex") if defaults else argparse.SUPPRESS,
        help="codex executable when standalone access is selected",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-goalctl",
        description="Manage Codex thread goals through codex app-server.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {CLIENT_VERSION}"
    )
    add_common_options(parser, defaults=True)

    sub = parser.add_subparsers(dest="command", required=True)

    get = sub.add_parser(
        "get", help="read goal status and objective, or counters with --json",
        description="Text prints status and objective, exiting 1 for no goal. "
                    "Use --json for counters and a successful null result when absent.",
    )
    get.add_argument("thread_id")
    add_common_options(get, defaults=False)
    get.set_defaults(func=cmd_get)

    update = sub.add_parser(
        "update", help="edit without resetting usage",
        description="Keep existing counters. An objective can create a missing goal. "
                    "Status or budget changes alone require an existing goal.",
    )
    update.add_argument("thread_id")
    update.add_argument("objective", nargs="?", help='new goal text, or "-" to read stdin')
    update.add_argument("--status", choices=sorted(STATUSES))
    budget = update.add_mutually_exclusive_group()
    budget.add_argument(
        "--token-budget", type=positive_int, help="total allowance including tokens already used"
    )
    budget.add_argument(
        "--clear-token-budget",
        action="store_true",
        help="remove the explicit budget (a configured maximum still applies)",
    )
    add_common_options(update, defaults=False)
    update.set_defaults(func=cmd_update)

    replace = sub.add_parser(
        "replace", help="clear any goal, then create a fresh one",
        description="Clear then set in two requests, resetting usage. If the second request "
                    "fails the old goal is already gone. Use update to keep counters.",
    )
    replace.add_argument("thread_id")
    replace.add_argument("objective", help='goal text, or "-" to read stdin')
    replace.add_argument(
        "--status", choices=sorted(STATUSES), help="default: active, which may start work"
    )
    replace.add_argument(
        "--token-budget", type=positive_int, help="total token allowance for the new assignment"
    )
    add_common_options(replace, defaults=False)
    replace.set_defaults(func=cmd_replace)

    clear = sub.add_parser("clear", help="clear a thread goal")
    clear.add_argument("thread_id")
    add_common_options(clear, defaults=False)
    clear.set_defaults(func=cmd_clear)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:
        return 1
    except (GoalctlError, OSError) as exc:
        print(f"codex-goalctl: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
