from __future__ import annotations

import argparse
import math
from pathlib import Path

from .cache import default_database_path
from .cache_commands import cmd_cache_clear, cmd_cache_info
from .commands import (
    cmd_export,
    cmd_inject,
    cmd_list,
    cmd_search,
    cmd_show,
)
from .constants import CLIENT_VERSION, DEFAULT_TIMEOUT
from .errors import MemoryctlError
from .generation import DEFAULT_EFFORT, DEFAULT_MODEL
from .generated_commands import cmd_diff, cmd_index, cmd_summarize
from .indexing import TimeBoundary, parse_time_boundary

STATE_HELP = "SOURCE@latest, SOURCE@index:N, SOURCE@window:N or SOURCE@m:PREFIX"


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive finite number") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return parsed


def nonnegative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be zero or greater") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def positive_int(value: str) -> int:
    parsed = nonnegative_int(value)
    if parsed == 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def nonempty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def index_time_boundary(value: str) -> TimeBoundary:
    try:
        return parse_time_boundary(value)
    except MemoryctlError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def add_global_options(parser: argparse.ArgumentParser, *, defaults: bool) -> None:
    parser.add_argument(
        "--codex-home",
        default=None if defaults else argparse.SUPPRESS,
        help="Codex home containing sessions and archived_sessions",
    )
    parser.add_argument(
        "--endpoint",
        default="unix://" if defaults else argparse.SUPPRESS,
        help="app-server endpoint used for task names and injection",
    )
    parser.add_argument(
        "--timeout",
        type=positive_float,
        default=DEFAULT_TIMEOUT if defaults else argparse.SUPPRESS,
        help="app-server request timeout in seconds",
    )
    parser.add_argument(
        "--tree",
        type=nonempty,
        default=None if defaults else argparse.SUPPRESS,
        metavar="THREAD_ID",
        help="thread id that scopes canonical task-name resolution",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False if defaults else argparse.SUPPRESS,
        help="print JSON output",
    )


def add_generation_options(
    parser: argparse.ArgumentParser,
    *,
    include_focus: bool,
    include_jobs: bool,
) -> None:
    parser.add_argument(
        "--database",
        type=Path,
        default=default_database_path(),
        help="private SQLite cache for generated memory text",
    )
    parser.add_argument(
        "--model",
        type=nonempty,
        default=DEFAULT_MODEL,
        help=f"subscription model used for generation (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--effort",
        choices=("minimal", "low", "medium", "high", "xhigh", "max"),
        default=DEFAULT_EFFORT,
        help=f"reasoning effort used for generation (default: {DEFAULT_EFFORT})",
    )
    cache_mode = parser.add_mutually_exclusive_group()
    cache_mode.add_argument(
        "--cache-only",
        action="store_true",
        help="read matching cached text only, fail on a miss without calling a model",
    )
    cache_mode.add_argument(
        "--refresh",
        action="store_true",
        help="regenerate and replace matching cached output",
    )
    cache_mode.add_argument(
        "--no-cache",
        action="store_true",
        help="generate without reading or writing the plaintext cache",
    )
    if include_focus:
        parser.add_argument(
            "--focus",
            type=nonempty,
            help="caller-supplied subject to emphasize in the generated text",
        )
    if include_jobs:
        parser.add_argument(
            "--jobs",
            type=positive_int,
            default=4,
            help="maximum concurrent generation requests (default: 4)",
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-memoryctl",
        description=(
            "Locate, describe, compare, export, and inject Codex compaction memory."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {CLIENT_VERSION}"
    )
    add_global_options(parser, defaults=True)
    sub = parser.add_subparsers(dest="command", required=True)

    cache = sub.add_parser("cache", help="inspect or clear generated plaintext")
    cache_sub = cache.add_subparsers(dest="cache_command", required=True)
    cache_info = cache_sub.add_parser("info", help="show cache location and contents")
    cache_info.add_argument(
        "--database",
        type=Path,
        default=default_database_path(),
        help="private SQLite cache for generated memory text",
    )
    cache_info.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="print JSON output",
    )
    cache_info.set_defaults(func=cmd_cache_info)
    cache_clear = cache_sub.add_parser("clear", help="remove all cached descriptions")
    cache_clear.add_argument(
        "--database",
        type=Path,
        default=default_database_path(),
        help="private SQLite cache for generated memory text",
    )
    cache_clear.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="print JSON output",
    )
    cache_clear.set_defaults(func=cmd_cache_clear)

    list_parser = sub.add_parser(
        "list", help="list memory checkpoints and standalone memory sightings"
    )
    list_parser.add_argument(
        "source",
        nargs="?",
        help="thread id, task name, or rollout path (default: CODEX_THREAD_ID)",
    )
    list_parser.add_argument(
        "--origin",
        choices=("all", "checkpoint", "standalone"),
        default="all",
        help="restrict observations by origin",
    )
    list_parser.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="newest observations to print; 0 prints all (default: 20)",
    )
    add_global_options(list_parser, defaults=False)
    list_parser.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="show one memory observation without its blob")
    show.add_argument("state", help=STATE_HELP)
    add_global_options(show, defaults=False)
    show.set_defaults(func=cmd_show)

    summarize = sub.add_parser(
        "summarize",
        help="describe one memory using the cache or a subscription model",
    )
    summarize.add_argument("state", help=STATE_HELP)
    add_generation_options(summarize, include_focus=True, include_jobs=False)
    add_global_options(summarize, defaults=False)
    summarize.set_defaults(func=cmd_summarize)

    diff = sub.add_parser(
        "diff",
        help="compare two memories using the cache or a subscription model",
    )
    diff.add_argument("older", help=STATE_HELP)
    diff.add_argument("newer", help=STATE_HELP)
    add_generation_options(diff, include_focus=True, include_jobs=False)
    add_global_options(diff, defaults=False)
    diff.set_defaults(func=cmd_diff)

    index = sub.add_parser(
        "index",
        help="describe checkpoints, calling a subscription model on cache misses",
        description="Each missing description uses a subscription model unless you pass --cache-only.",
    )
    index.add_argument(
        "source",
        nargs="?",
        help="thread id, task name, or rollout path (default: CODEX_THREAD_ID)",
    )
    index.add_argument(
        "--from-index",
        type=positive_int,
        help="first global compaction index to include (indices start at 1)",
    )
    index.add_argument(
        "--to-index",
        type=positive_int,
        help="last global compaction index to include (indices may have gaps)",
    )
    index.add_argument(
        "--since",
        type=index_time_boundary,
        help="include checkpoints on or after this UTC date or RFC3339 timestamp",
    )
    index.add_argument(
        "--until",
        type=index_time_boundary,
        help="include checkpoints on or before this UTC date or RFC3339 timestamp",
    )
    index.add_argument(
        "--limit",
        type=nonnegative_int,
        default=10,
        help="newest matching checkpoints to render; 0 renders all (default: 10)",
    )
    index.add_argument(
        "--no-records",
        action="store_true",
        help=(
            "generate and cache selected descriptions but print only counts "
            "and bounds"
        ),
    )
    add_generation_options(index, include_focus=False, include_jobs=True)
    add_global_options(index, defaults=False)
    index.set_defaults(func=cmd_index)

    search = sub.add_parser(
        "search",
        help="find transcript text and the first later memory checkpoint",
    )
    search.add_argument(
        "source",
        help="thread id, task name, or rollout path",
    )
    search.add_argument("query", type=nonempty, help="text or pattern to find")
    search.add_argument(
        "--match",
        choices=("tokens", "phrase", "regex"),
        default="tokens",
        help="match all query tokens across a checkpoint segment, a phrase, or a regex",
    )
    search.add_argument(
        "--limit",
        type=nonnegative_int,
        default=20,
        help="candidate segments to print; 0 prints all",
    )
    search.add_argument(
        "--context",
        type=nonnegative_int,
        default=1,
        help="ordinary messages around each matching message",
    )
    add_global_options(search, defaults=False)
    search.set_defaults(func=cmd_search)

    export = sub.add_parser("export", help="write a portable memory export")
    export.add_argument("state", help=STATE_HELP)
    export.add_argument(
        "--output",
        "-o",
        required=True,
        help="new output file, or - for explicit stdout",
    )
    export.add_argument(
        "--full-checkpoint",
        action="store_true",
        help="include the checkpoint's retained history instead of memory only",
    )
    export.add_argument(
        "--force",
        action="store_true",
        help="replace an existing output file",
    )
    add_global_options(export, defaults=False)
    export.set_defaults(func=cmd_export)

    inject = sub.add_parser(
        "inject", help="append compaction memory with explicit binding and framing"
    )
    target = inject.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--self",
        dest="self_target",
        action="store_true",
        help=(
            "inject into this active CODEX_THREAD_ID with current-turn binding "
            "and perspective boundaries"
        ),
    )
    target.add_argument(
        "--to",
        dest="target",
        type=nonempty,
        metavar="TARGET",
        help=(
            "inject into a loaded thread id or task name; defaults to source "
            "turn association"
        ),
    )
    source = inject.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--state",
        action="append",
        type=nonempty,
        help=f"{STATE_HELP}. Repeat for an ordered memory-only batch.",
    )
    source.add_argument("--file", type=nonempty, help="portable memory export, or - for stdin")
    inject.add_argument(
        "--full-checkpoint",
        action="store_true",
        help=(
            "append one source checkpoint's retained history without memory-only "
            "framing; valid only with --to"
        ),
    )
    inject.add_argument(
        "--purpose",
        type=nonempty,
        help=(
            "caller intent; included in the closing perspective boundary for "
            "memory-only transfer and unavailable with --framing none"
        ),
    )
    inject.add_argument(
        "--binding",
        choices=("source", "current"),
        help=(
            "turn association for memory-only transfer; defaults to current for "
            "--self and source for --to"
        ),
    )
    inject.add_argument(
        "--framing",
        choices=("boundaries", "none"),
        help=(
            "surround memory with attributed perspective boundaries or omit the "
            "surrounding items (memory-only default: boundaries)"
        ),
    )
    inject.add_argument(
        "--expect-no-turns",
        action="store_true",
        help=(
            "refuse an external transfer if the target already has a materialized "
            "turn"
        ),
    )
    inject.add_argument(
        "--allow-duplicate",
        action="store_true",
        help=(
            "repeat memory within the requested batch or already present in "
            "the target's current history"
        ),
    )
    inject.add_argument(
        "--allow-non-openai",
        action="store_true",
        help="attempt injection when the target provider is not OpenAI",
    )
    inject.add_argument(
        "--preview",
        action="store_true",
        help="validate and describe the transfer without appending any items",
    )
    add_global_options(inject, defaults=False)
    inject.set_defaults(func=cmd_inject)

    return parser
