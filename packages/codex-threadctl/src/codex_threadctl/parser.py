from __future__ import annotations

import argparse
import math
from pathlib import Path

from .commands import (
    cmd_agents,
    cmd_create,
    cmd_configure,
    cmd_inspect,
    cmd_interrupt,
    cmd_items,
    cmd_list,
    cmd_loaded,
    cmd_message,
    cmd_messages,
    cmd_notify,
    cmd_resume,
    cmd_resolve,
    cmd_search,
    cmd_start,
    cmd_status,
    cmd_steer,
    cmd_terminals,
    cmd_terminate_terminal,
    cmd_wake,
)
from .constants import CLIENT_VERSION, DEFAULT_TIMEOUT
from .communication_commands import cmd_input, cmd_send
from .recovery import default_state_path
from .recovery_commands import cmd_recovery


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive finite number") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return parsed


def nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def nonempty_text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def add_global_options(parser: argparse.ArgumentParser, *, defaults: bool) -> None:
    parser.add_argument(
        "--endpoint",
        default="unix://" if defaults else argparse.SUPPRESS,
        help="app-server endpoint: unix://, unix://PATH, ws://HOST:PORT, or wss://HOST:PORT",
    )
    parser.add_argument(
        "--state", type=Path,
        default=default_state_path() if defaults else argparse.SUPPRESS,
        help="thread recovery settings database",
    )
    parser.add_argument(
        "--timeout",
        type=positive_float,
        default=DEFAULT_TIMEOUT if defaults else argparse.SUPPRESS,
        help="app-server request timeout in seconds",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False if defaults else argparse.SUPPRESS,
        help="print JSON output",
    )


def add_item_range_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--turn",
        metavar="TURN_ID",
        type=nonempty_text,
        help="restrict results to one turn",
    )
    parser.add_argument(
        "--after",
        type=nonempty_text,
        nargs=2,
        metavar=("TURN_ID", "ITEM_ID"),
        help="read forward from this item (exclusive)",
    )
    parser.add_argument(
        "--before",
        type=nonempty_text,
        nargs=2,
        metavar=("TURN_ID", "ITEM_ID"),
        help="end before this item (exclusive)",
    )


def add_tree_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tree",
        type=nonempty_text,
        metavar="THREAD_ID",
        help=(
            "thread id that scopes canonical task name resolution "
            "(default: CODEX_THREAD_ID)"
        ),
    )


def add_settings_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", type=nonempty_text, help="model for subsequent turns")
    parser.add_argument(
        "--effort", type=nonempty_text, help="reasoning effort supported by the model",
    )
    parser.add_argument(
        "--permission-profile", type=nonempty_text,
        help="existing named or built-in permission profile",
    )
    parser.add_argument(
        "--approval-policy", choices=("untrusted", "on-request", "never"),
        help="approval policy override",
    )


def add_resume_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--resume", action="store_true",
        help="load the target if needed; an active goal may continue during loading",
    )
    parser.add_argument(
        "--config-file", type=nonempty_text,
        help="with --resume, override remembered settings using caller-local TOML during cold loading",
    )
    add_recovery_option(parser)


def add_recovery_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--no-recovery", action="store_true",
        help="do not read or save local recovery overrides for this command",
    )


def add_message_options(parser: argparse.ArgumentParser) -> None:
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("message", nargs="?", type=nonempty_text, help="message text")
    source.add_argument("--stdin", action="store_true", help="read message text from standard input")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-threadctl",
        description="Inspect and control Codex threads on one app-server. "
                    "Use send for agent messages, wake for attention alone, "
                    "and input for deliberate user instructions.",
        epilog="Run codex-threadctl COMMAND --help for options and behavior.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {CLIENT_VERSION}"
    )
    add_global_options(parser, defaults=True)
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    create = sub.add_parser(
        "create",
        help="create an independently controlled root thread",
        description="Create a persisted worker and print its id without starting a turn. "
                    "Defaults come from the server, not the calling thread. "
                    "Use --json to see returned settings.",
    )
    create.add_argument(
        "--config-file", type=nonempty_text,
        help="caller-local TOML settings sent as native configuration overrides; explicit flags win",
    )
    add_recovery_option(create)
    create.add_argument(
        "--cwd",
        required=True,
        type=nonempty_text,
        help="working directory for the new thread",
    )
    create.add_argument(
        "--model",
        type=nonempty_text,
        help="model override; otherwise use configured defaults",
    )
    create.add_argument(
        "--model-provider",
        type=nonempty_text,
        help="model provider override; otherwise use configured defaults",
    )
    create.add_argument(
        "--effort", type=nonempty_text,
        help="reasoning effort; otherwise use configured defaults",
    )
    create.add_argument(
        "--approval-policy",
        choices=("untrusted", "on-request", "never"),
        help="approval behavior (never prevents prompts without granting access)",
    )
    permission_mode = create.add_mutually_exclusive_group()
    permission_mode.add_argument(
        "--sandbox",
        choices=("read-only", "workspace-write", "danger-full-access"),
        help="sandbox mode for the new thread; otherwise use configuration defaults",
    )
    permission_mode.add_argument(
        "--permission-profile",
        type=nonempty_text,
        help="existing filesystem and network policy, distinct from a model or agent role",
    )
    permission_mode.add_argument(
        "--dangerously-bypass-approvals-and-sandbox",
        action="store_true",
        help="create with approval policy never and danger-full-access sandbox",
    )
    add_global_options(create, defaults=False)
    create.set_defaults(func=cmd_create)

    loaded = sub.add_parser("loaded", help="list loaded thread ids")
    add_global_options(loaded, defaults=False)
    loaded.set_defaults(func=cmd_loaded)

    agents = sub.add_parser(
        "agents",
        help="list the spawned-agent tree containing a thread",
    )
    agents.add_argument(
        "thread_id",
        nargs="?",
        help=(
            "any thread id or canonical task name in the tree "
            "(default: CODEX_THREAD_ID)"
        ),
    )
    add_tree_option(agents)
    add_global_options(agents, defaults=False)
    agents.set_defaults(func=cmd_agents)

    resolve = sub.add_parser(
        "resolve",
        help="resolve one canonical task name to a thread id",
    )
    resolve.add_argument(
        "agent_path",
        metavar="TASK_NAME",
        help="canonical task name such as /root/reviewer",
    )
    add_tree_option(resolve)
    add_global_options(resolve, defaults=False)
    resolve.set_defaults(func=cmd_resolve)

    list_parser = sub.add_parser("list", help="list persisted threads")
    relation = list_parser.add_mutually_exclusive_group()
    relation.add_argument(
        "--parent",
        metavar="THREAD_ID",
        help="list threads spawned directly by this thread",
    )
    relation.add_argument(
        "--ancestor",
        metavar="THREAD_ID",
        help="list spawned descendants at any depth",
    )
    list_parser.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="threads to return; 0 reads all matching threads",
    )
    list_parser.add_argument(
        "--sort",
        choices=("created", "recency", "updated"),
        default="recency",
        help="newest-first ordering (default: recency)",
    )
    add_tree_option(list_parser)
    add_global_options(list_parser, defaults=False)
    list_parser.set_defaults(func=cmd_list)

    search = sub.add_parser("search", help="search persisted thread content")
    search.add_argument("search_term", type=nonempty_text)
    search.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="threads to return; 0 reads all matching threads",
    )
    search.add_argument(
        "--sort",
        choices=("created", "recency", "updated"),
        default="recency",
        help="newest-first ordering (default: recency)",
    )
    add_global_options(search, defaults=False)
    search.set_defaults(func=cmd_search)

    status = sub.add_parser("status", help="show loaded state and thread status")
    status.add_argument("thread_id")
    add_tree_option(status)
    add_global_options(status, defaults=False)
    status.set_defaults(func=cmd_status)

    inspect = sub.add_parser(
        "inspect", help="show current state and recent activity",
        description="Read thread state, goal, recent turns and local rollout observations. "
                    "For a live status check alone use status.",
    )
    inspect.add_argument("thread_id")
    add_tree_option(inspect)
    inspect.add_argument(
        "--items",
        type=nonnegative_int,
        default=12,
        help="recent latest-turn items to print; 0 prints all",
    )
    inspect.add_argument(
        "--brief",
        action="store_true",
        help="request turn summaries without tool activity and preview long text (JSON keeps full values)",
    )
    inspect.add_argument(
        "--no-previous",
        action="store_true",
        help="omit the previous turn and its response",
    )
    add_global_options(inspect, defaults=False)
    inspect.set_defaults(func=cmd_inspect)

    messages = sub.add_parser(
        "messages", help="preview recent user and agent messages",
        description="Show the latest matches in chronological order. With --after, "
                    "show the first matches after that item. Use --json for retained text "
                    "or message THREAD_ID TURN_ID ITEM_ID to open one preview.",
    )
    messages.add_argument("thread_id")
    add_tree_option(messages)
    messages.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="number of messages (default 20, 0 for the entire selected range)",
    )
    add_item_range_options(messages)
    add_global_options(messages, defaults=False)
    messages.set_defaults(func=cmd_messages)

    items = sub.add_parser(
        "items",
        help="list activity including messages, commands and compactions",
        description="Show the latest matching items in chronological order. With --after, "
                    "show the first matches after that item. Boundaries may have any type.",
    )
    items.add_argument("thread_id")
    add_tree_option(items)
    items.add_argument(
        "--type",
        dest="types",
        action="append",
        default=[],
        metavar="TYPE",
        type=nonempty_text,
        help="filter by native type, e.g. contextCompaction or commandExecution (repeatable)",
    )
    items.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="number of items (default 20, 0 for the entire selected range)",
    )
    add_item_range_options(items)
    add_global_options(items, defaults=False)
    items.set_defaults(func=cmd_items)

    message = sub.add_parser(
        "message",
        help="print the retained text of one conversation message",
    )
    message.add_argument("thread_id")
    message.add_argument("turn_id")
    message.add_argument("item_id")
    add_tree_option(message)
    add_global_options(message, defaults=False)
    message.set_defaults(func=cmd_message)

    send = sub.add_parser(
        "send", help="send agent context, optionally waking the target",
        description="Send a report, question or request as agent context. "
                    "--wake also requests attention if stopped. If only the wake fails, "
                    "inspect the recipient before retrying wake alone.",
    )
    send.add_argument("thread_id")
    add_message_options(send)
    send.add_argument(
        "--from", dest="author", type=nonempty_text, help="author identity (default: CODEX_THREAD_ID)",
    )
    send.add_argument("--wake", action="store_true", help="also request attention if stopped")
    add_resume_options(send)
    add_tree_option(send)
    add_global_options(send, defaults=False)
    send.set_defaults(func=cmd_send)

    input_parser = sub.add_parser(
        "input", help="submit deliberate user input; --turn steers an exact turn",
        description="Submit user-role input. For agent communication use send. "
                    "Without --turn, the target must be loaded and stopped.",
    )
    input_parser.add_argument("thread_id")
    add_message_options(input_parser)
    input_parser.add_argument(
        "--turn", type=nonempty_text, help="expected active turn id; otherwise require a stopped thread",
    )
    add_tree_option(input_parser)
    add_global_options(input_parser, defaults=False)
    input_parser.set_defaults(func=cmd_input)

    start = sub.add_parser("start", help="compatibility: input without --turn (user role)")
    start.add_argument("thread_id", help="loaded thread in idle or systemError state")
    start.add_argument("message", type=nonempty_text)
    add_tree_option(start)
    add_global_options(start, defaults=False)
    start.set_defaults(func=cmd_start)

    notify = sub.add_parser(
        "notify",
        help="compatibility: send without --wake (agent role)",
    )
    notify.add_argument("thread_id", help="loaded thread to receive the notice")
    notify.add_argument(
        "--from",
        dest="author",
        type=nonempty_text,
        help="author identity (default: CODEX_THREAD_ID)",
    )
    notify.add_argument("message", type=nonempty_text, help="advisory notice text")
    add_tree_option(notify)
    add_global_options(notify, defaults=False)
    notify.set_defaults(func=cmd_notify)

    wake = sub.add_parser(
        "wake",
        help="continue retained context without a message; --resume permits loading",
        description="Request an empty turn if stopped; leave active work running. "
                    "Loading requires --resume and may itself continue an active goal.",
    )
    wake.add_argument("thread_id", help="target thread; active work is left running")
    add_resume_options(wake)
    add_tree_option(wake)
    add_global_options(wake, defaults=False)
    wake.set_defaults(func=cmd_wake)

    steer = sub.add_parser("steer", help="compatibility: input --turn (user role)")
    steer.add_argument("thread_id")
    steer.add_argument("turn_id", type=nonempty_text)
    steer.add_argument("message", type=nonempty_text)
    add_tree_option(steer)
    add_global_options(steer, defaults=False)
    steer.set_defaults(func=cmd_steer)

    interrupt = sub.add_parser("interrupt", help="request interruption of one turn")
    interrupt.add_argument("thread_id")
    interrupt.add_argument("turn_id")
    interrupt.add_argument(
        "--wait",
        action="store_true",
        help="wait for the turn to reach a terminal status",
    )
    add_tree_option(interrupt)
    add_global_options(interrupt, defaults=False)
    interrupt.set_defaults(func=cmd_interrupt)

    terminals = sub.add_parser(
        "terminals",
        help="list running terminal processes for a loaded thread",
    )
    terminals.add_argument("thread_id")
    terminals.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="terminals to return; 0 reads all",
    )
    add_tree_option(terminals)
    add_global_options(terminals, defaults=False)
    terminals.set_defaults(func=cmd_terminals)

    terminate_terminal = sub.add_parser(
        "terminate-terminal",
        help="terminate one running terminal by process id",
    )
    terminate_terminal.add_argument("thread_id")
    terminate_terminal.add_argument("process_id")
    terminate_terminal.add_argument(
        "--item",
        dest="item_id",
        required=True,
        help="expected item id from the current terminals listing",
    )
    add_tree_option(terminate_terminal)
    add_global_options(terminate_terminal, defaults=False)
    terminate_terminal.set_defaults(func=cmd_terminate_terminal)

    configure = sub.add_parser("configure", help="update a loaded thread's settings for subsequent turns")
    configure.add_argument("thread_id")
    add_settings_options(configure)
    add_tree_option(configure)
    add_global_options(configure, defaults=False)
    configure.set_defaults(func=cmd_configure)

    resume = sub.add_parser("load", aliases=["resume"], help="load persisted state; may continue an active goal")
    resume.add_argument("thread_id")
    resume.add_argument(
        "--continue-goal",
        action="store_true",
        required=True,
        help="acknowledge that resume can continue an active goal",
    )
    add_settings_options(resume)
    resume.add_argument(
        "--config-file", type=nonempty_text,
        help="override remembered settings using caller-local TOML while cold loading",
    )
    add_recovery_option(resume)
    add_tree_option(resume)
    add_global_options(resume, defaults=False)
    resume.set_defaults(func=cmd_resume)

    recovery = sub.add_parser("recovery", help="inspect, replace, or forget local cold-loading overrides")
    recovery.add_argument("thread_id")
    operation = recovery.add_mutually_exclusive_group()
    operation.add_argument("--config-file", help="replace the record from caller-local TOML; no live changes")
    operation.add_argument("--forget", action="store_true", help="remove this endpoint's record")
    recovery.add_argument("--values", action="store_true", help="show saved values as well as keys")
    add_tree_option(recovery)
    add_global_options(recovery, defaults=False)
    recovery.set_defaults(func=cmd_recovery)

    return parser
