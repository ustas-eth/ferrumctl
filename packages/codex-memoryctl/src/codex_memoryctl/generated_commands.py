from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .commands import current_thread_id, load_state, resolve_source
from .errors import MemoryctlError
from .generation import GenerationResult, diff_prompt, generate, summary_prompt
from .indexing import select_checkpoints, uncompacted_message_count
from .rollouts import (
    MemoryState,
    RolloutMemory,
    load_rollout,
    memory_ref,
    resolve_codex_home,
)
from .selectors import StateReference, parse_state_reference


def generation_metadata(result: GenerationResult) -> dict[str, Any]:
    artifact = result.artifact
    return {
        "cacheHit": result.cache_hit,
        "artifactKey": artifact.key,
        "model": artifact.model,
        "effort": artifact.effort,
        "createdAt": artifact.created_at,
        "elapsedSeconds": artifact.elapsed_seconds,
        "attempts": artifact.attempts,
        "usage": artifact.usage,
        "responseId": artifact.response_id,
    }


def _rollout_compaction_count(rollout: RolloutMemory) -> int:
    return rollout.compaction_count or max(
        (
            item.checkpoint_index or 0
            for item in rollout.states
            if item.origin == "checkpoint"
        ),
        default=0,
    )


async def generated_text(
    args: argparse.Namespace,
    *,
    operation: str,
    states: list[MemoryState],
    prompt: str,
) -> GenerationResult:
    return await asyncio.to_thread(
        generate,
        Path(args.database),
        resolve_codex_home(args.codex_home),
        operation=operation,
        states=states,
        prompt=prompt,
        model=args.model,
        effort=args.effort,
        refresh=args.refresh,
        use_cache=not args.no_cache,
        cache_only=args.cache_only,
    )


def latest_checkpoint_status(
    args: argparse.Namespace,
    state: MemoryState,
    value: str,
) -> tuple[int | None, bool]:
    if (
        parse_state_reference(value).selector != "latest"
        or state.origin != "checkpoint"
        or not state.rollout_path.is_file()
    ):
        return None, False
    rollout = load_rollout(
        resolve_codex_home(args.codex_home),
        str(state.rollout_path),
        include_messages=True,
    )
    compaction_count = _rollout_compaction_count(rollout)
    current = next(
        (
            item
            for item in rollout.states
            if item.origin == "checkpoint"
            and item.checkpoint_index == compaction_count
        ),
        None,
    )
    selected_latest = (
        current is not None
        and current.memory_id == state.memory_id
        and current.checkpoint_index == state.checkpoint_index
    )
    if not selected_latest:
        return None, True
    return uncompacted_message_count(rollout), False


async def cmd_summarize(args: argparse.Namespace) -> int:
    state = await load_state(args.state, args)
    result = await generated_text(
        args,
        operation="summarize-v1",
        states=[state],
        prompt=summary_prompt(args.focus),
    )
    tail_messages, source_advanced = latest_checkpoint_status(args, state, args.state)
    output = {
        "operation": "summarize",
        "state": state.metadata(),
        "text": result.artifact.text,
        "generation": generation_metadata(result),
        "database": (
            str(Path(args.database).expanduser()) if not args.no_cache else None
        ),
        "cacheEnabled": not args.no_cache,
        "sourceAdvanced": source_advanced,
        "hasUncompactedTail": bool(tail_messages),
        "uncompactedMessageCount": tail_messages,
    }
    if args.json:
        print(json.dumps(output, indent=2))
    else:
        print(result.artifact.text)
        if tail_messages:
            print(
                f"codex-memoryctl: {tail_messages} conversation message(s) follow "
                f"checkpoint {state.checkpoint_index}; "
                "this summary does not describe the uncompacted tail",
                file=sys.stderr,
            )
        if source_advanced:
            print(
                "codex-memoryctl: rollout advanced while the summary was generated; "
                "rerun @latest to describe the new checkpoint",
                file=sys.stderr,
            )
    return 0


async def cmd_diff(args: argparse.Namespace) -> int:
    older = await load_state(args.older, args)
    newer = await load_state(args.newer, args)
    result = await generated_text(
        args,
        operation="diff-v1",
        states=[older, newer],
        prompt=diff_prompt(args.focus),
    )
    _, older_source_advanced = latest_checkpoint_status(args, older, args.older)
    _, newer_source_advanced = latest_checkpoint_status(args, newer, args.newer)
    output = {
        "operation": "diff",
        "older": older.metadata(),
        "newer": newer.metadata(),
        "text": result.artifact.text,
        "generation": generation_metadata(result),
        "database": (
            str(Path(args.database).expanduser()) if not args.no_cache else None
        ),
        "cacheEnabled": not args.no_cache,
        "olderSourceAdvanced": older_source_advanced,
        "newerSourceAdvanced": newer_source_advanced,
    }
    if args.json:
        print(json.dumps(output, indent=2))
    else:
        print(result.artifact.text)
        if older_source_advanced or newer_source_advanced:
            changed = []
            if older_source_advanced:
                changed.append("older")
            if newer_source_advanced:
                changed.append("newer")
            print(
                "codex-memoryctl: "
                + " and ".join(changed)
                + " @latest source advanced while the diff was generated; rerun "
                "to compare the new checkpoint",
                file=sys.stderr,
            )
    return 0


async def cmd_index(args: argparse.Namespace) -> int:
    if args.no_records and args.no_cache:
        raise MemoryctlError("--no-records with --no-cache would discard all descriptions")
    source = current_thread_id(args.source, "source thread")
    reference = await resolve_source(StateReference(source, "latest"), args)
    codex_home = resolve_codex_home(args.codex_home)
    rollout = load_rollout(
        codex_home,
        reference.source,
        include_messages=True,
    )
    selection = select_checkpoints(
        [state for state in rollout.states if state.origin == "checkpoint"],
        from_index=args.from_index,
        to_index=args.to_index,
        since=args.since,
        until=args.until,
        limit=args.limit,
    )

    semaphore = asyncio.Semaphore(args.jobs)
    progress_enabled = args.no_records and len(selection.selected_positions) > 1
    progress_total = len(selection.selected_positions)
    progress_completed = 0
    progress_generated = 0
    progress_cached = 0
    progress_stride = max(1, (progress_total + 9) // 10)
    if progress_enabled:
        print(
            "codex-memoryctl: preparing "
            f"{progress_total} checkpoint descriptions with {args.jobs} jobs; "
            "record text is omitted",
            file=sys.stderr,
            flush=True,
        )

    async def build(position: int) -> tuple[int, GenerationResult]:
        nonlocal progress_completed, progress_generated, progress_cached
        async with semaphore:
            if position == 0:
                result = await generated_text(
                    args,
                    operation="summarize-v1",
                    states=[selection.states[position]],
                    prompt=summary_prompt(),
                )
            else:
                result = await generated_text(
                    args,
                    operation="diff-v1",
                    states=[
                        selection.states[position - 1],
                        selection.states[position],
                    ],
                    prompt=diff_prompt(),
                )
            progress_completed += 1
            if result.cache_hit:
                progress_cached += 1
            else:
                progress_generated += 1
            if progress_enabled and (
                progress_completed == progress_total
                or progress_completed % progress_stride == 0
            ):
                print(
                    "codex-memoryctl: prepared "
                    f"{progress_completed}/{progress_total} "
                    f"(generated={progress_generated} cached={progress_cached})",
                    file=sys.stderr,
                    flush=True,
                )
            return position, result

    built = await asyncio.gather(
        *(build(position) for position in selection.selected_positions),
        return_exceptions=True,
    )
    failures: list[tuple[int, BaseException]] = []
    completed: list[tuple[int, GenerationResult]] = []
    for position, value in zip(selection.selected_positions, built):
        if isinstance(value, BaseException):
            failures.append((position, value))
        else:
            completed.append(value)
    if failures:
        position, error = failures[0]
        first = selection.states[position].checkpoint_index
        retained = ""
        if completed and not args.no_cache and not args.cache_only:
            retained = " Completed entries were cached."
        raise MemoryctlError(
            f"index failed for {len(failures)} of {len(built)} checkpoints."
            f"{retained} First error at index:{first}: {error}"
        )
    results = {position: result for position, result in completed}
    records = []
    for position in selection.selected_positions:
        state = selection.states[position]
        result = results[position]
        records.append(
            {
                "position": state.checkpoint_index,
                "reference": f"{state.thread_id}@{memory_ref(state.memory_id)}",
                "observedAt": state.observed_at,
                "text": result.artifact.text,
                "cacheHit": result.cache_hit,
                "artifactKey": result.artifact.key,
            }
        )
    refreshed = load_rollout(
        codex_home,
        reference.source,
        include_messages=True,
    )
    initial_checkpoints = [state.memory_id for state in selection.states]
    refreshed_checkpoints = [
        state
        for state in refreshed.states
        if state.origin == "checkpoint"
    ]
    current_checkpoints = [state.memory_id for state in refreshed_checkpoints]
    initial_compaction_count = _rollout_compaction_count(rollout)
    refreshed_compaction_count = _rollout_compaction_count(refreshed)
    source_advanced = (
        refreshed_compaction_count != initial_compaction_count
        or current_checkpoints != initial_checkpoints
    )
    tail_messages = uncompacted_message_count(refreshed)
    if not refreshed_checkpoints:
        raise MemoryctlError("the rollout changed and has no portable checkpoints left")
    latest_portable_index = refreshed_checkpoints[-1].checkpoint_index
    latest_compaction_portable = (
        latest_portable_index == refreshed_compaction_count
    )
    first_state = selection.selected_states[0]
    last_state = selection.selected_states[-1]
    first_index = first_state.checkpoint_index
    last_index = last_state.checkpoint_index
    assert first_index is not None
    assert last_index is not None

    output = {
        "operation": "index",
        "threadId": rollout.thread_id,
        "rolloutPath": str(rollout.path),
        "database": (
            str(Path(args.database).expanduser()) if not args.no_cache else None
        ),
        "cacheEnabled": not args.no_cache,
        "model": args.model,
        "effort": args.effort,
        "checkpointCount": len(selection.states),
        "compactionCount": refreshed_compaction_count,
        "latestPortableCheckpointIndex": latest_portable_index,
        "latestCompactionPortable": latest_compaction_portable,
        "matchingCheckpointCount": len(selection.matching_positions),
        "selectedCheckpointCount": len(selection.selected_positions),
        "generatedCount": sum(not result.cache_hit for result in results.values()),
        "cachedCount": sum(result.cache_hit for result in results.values()),
        "sourceAdvanced": source_advanced,
        "hasUncompactedTail": tail_messages > 0,
        "uncompactedMessageCount": tail_messages,
        "selection": {
            "limit": args.limit,
            "fromIndex": args.from_index,
            "toIndex": args.to_index,
            "since": args.since.raw if args.since is not None else None,
            "until": args.until.raw if args.until is not None else None,
            "firstIndex": first_index,
            "lastIndex": last_index,
            "firstObservedAt": first_state.observed_at,
            "lastObservedAt": last_state.observed_at,
            "hasEarlier": selection.selected_positions[0] > 0,
            "hasLater": selection.selected_positions[-1] < len(selection.states) - 1,
        },
        "recordsIncluded": not args.no_records,
    }
    if not args.no_records:
        output["records"] = records
    if args.json:
        print(json.dumps(output, indent=2))
    else:
        if args.no_records:
            print(
                "\t".join(
                    (
                        "indexed",
                        rollout.thread_id,
                        f"selected={len(selection.selected_positions)}",
                        f"matching={len(selection.matching_positions)}",
                        f"reusable={len(selection.states)}",
                        f"compactions={refreshed_compaction_count}",
                        f"indices={first_index}-{last_index}",
                        f"generated={output['generatedCount']}",
                        f"cached={output['cachedCount']}",
                    )
                )
            )
        else:
            for record in records:
                print(
                    f"[index:{record['position']} "
                    f"{record['reference'].rsplit('@', 1)[-1]} "
                    f"{record['observedAt'] or '-'}]"
                )
                print(record["text"])
                print()
            summary = (
                "codex-memoryctl: rendered checkpoint indices "
                f"{first_index}-{last_index} "
                f"({len(selection.selected_positions)} of "
                f"{len(selection.matching_positions)} matching; "
                f"{len(selection.states)} reusable across "
                f"{refreshed_compaction_count} compactions; "
                f"generated={output['generatedCount']} cached={output['cachedCount']})"
            )
            if len(selection.selected_positions) < len(selection.matching_positions):
                summary += (
                    f"; use --to-index {first_index - 1} with the same bounds "
                    "for older checkpoints"
                )
            print(
                summary,
                file=sys.stderr,
            )
        if tail_messages:
            print(
                f"codex-memoryctl: {tail_messages} conversation message(s) follow "
                f"compaction {refreshed_compaction_count}; "
                "the index does not describe this uncompacted tail",
                file=sys.stderr,
            )
        if source_advanced:
            print(
                "codex-memoryctl: rollout advanced while the index was generated; "
                "rerun to include the new checkpoint",
                file=sys.stderr,
            )
        if not latest_compaction_portable:
            print(
                "codex-memoryctl: latest compaction "
                f"{refreshed_compaction_count} has no portable memory; "
                f"the index ends at checkpoint {latest_portable_index}",
                file=sys.stderr,
            )
    return 0
