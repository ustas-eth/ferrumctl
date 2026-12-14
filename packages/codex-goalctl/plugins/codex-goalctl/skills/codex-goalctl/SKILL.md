---
name: codex-goalctl
description: "Use to check a Codex goal’s status, token budget or usage, or to assign, pause, update or clear a goal on another Codex thread. Prefer built-in controls for your own goal. A parent-owned v2 child receives assignments through its native parent."
---

# Codex Goalctl

Use the worker's **thread id**. Read its current assignment before changing
it. `--json` includes counters, the effective budget and a null goal when absent.

```sh
codex-goalctl get THREAD_ID --json
```

## Choose whether to keep progress

- `update` preserves counters. Supply only what changes. An objective can also
  create a missing goal. A status or budget alone requires an existing one.
- `replace` resets progress by clearing the old goal, then setting a new one.
  If either step fails, read the goal again before retrying.
- `clear` removes the goal. Neither clearing nor pausing interrupts a running turn.

The budget is a **total**, including tokens already used. For example,
`codex-goalctl update THREAD_ID --token-budget 750000` sets the total to
750,000. Codex counts uncached input plus output across context windows.
A configured maximum can apply when omitting a budget or using
`--clear-token-budget`. There is no elapsed-time budget.

## Coordinate activation

An active goal can start work immediately. To set up a watch or finish
preparations first, create the assignment with `--status paused`, then activate
it with `update`. Check progress separately from write success.

```sh
codex-goalctl replace THREAD_ID "Review the parser and verify the fixes." --status paused --token-budget 500000
# After preparation
codex-goalctl update THREAD_ID --status active
```

Goalctl uses the default app-server at `unix://` when it holds the thread.
Otherwise it starts a short-lived server for persisted state. If a different
server holds the worker, select it with `--endpoint` so live accounting follows
the change. A `--standalone` write changes persisted state. The first turn
after a separate wake can use budget before the model sees that objective.

Setting a goal leaves earlier user instructions in the conversation. If their
framing has changed, see `references/coordination-principles.md` for deliberate
anchoring. An empty wake continues the existing conversation.

## Address the worker

A native v1 `agent_id` is a thread id. A canonical task name such as
`/root/reviewer` needs resolution for reads. Current Codex reserves changes
to parent-owned v2 children for their native parent.

When the threadctl skill is available, use these controls as needed.

- `codex-threadctl resolve /root/reviewer` uses `CODEX_THREAD_ID` to scope
  names. Otherwise pass `--tree THREAD_ID`.
- `codex-threadctl create --cwd "$PWD"` creates an independent root for direct
  control and prints its thread id.
- `codex-threadctl wake THREAD_ID --resume` permits loading an assigned worker
  on this server, reusing remembered recovery overrides.

## References

- Read `references/goal-lifecycle.md` for reset semantics, status transitions,
  token budgets, counters, and output behavior.
- Read `references/app-server-boundaries.md` for endpoint selection, live
  accounting, thread-id reachability, and goal-driven continuation.
- Read `references/coordination-principles.md` when goal changes or steering
  need renewed conversation framing, or when composing goals with other controls.
- Read `references/worker-workflows.md` for self-managed, coordinator-worker,
  supervision, and reviewer combinations.
