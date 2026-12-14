<!-- Generated from docs/worker-workflows.md. Do not edit directly. Run `python3 scripts/sync-skill-references.py`. -->

# Worker Workflows

These examples combine ferrumctl commands for self-managed threads,
coordinator-worker runs, and reviewer chains. Each package is optional. In an
agent session, use only commands whose skills are available unless the user
explicitly requests another installed command.

When the coordinator owns a native subagent handle, prefer native input, wait,
and result retrieval. Use an independent root when direct thread-id control must
remain available to another thread or host process.

## Self-Managed Thread

Use native goal tools for the current thread when available. A self-wake is
useful only when the current turn can end while later attention remains
scheduled:

```sh
SELF=${CODEX_THREAD_ID:?CODEX_THREAD_ID is not set}

codex-wakectl add time --after 30m --to "$SELF"
```

A goal-budget event requires the current goal to have a token budget. It can
reach an active turn when the warning remains valid during current work:

```sh
codex-wakectl add goal "$SELF" --tokens-left-lte 300000 \
  --notify-active --to "$SELF"
```

## Coordinator And Worker

When a worker may already have a goal, create the new assignment paused.
Bind the watch to that assignment before activating it.

```sh
MAIN=${CODEX_THREAD_ID:?CODEX_THREAD_ID is not set}
WORKER=$(codex-threadctl create --cwd "$PWD")

codex-goalctl replace "$WORKER" \
  "Review this package and mark the goal complete." --status paused --token-budget 500000

codex-wakectl add goal "$WORKER" \
  --status complete,blocked,budgetLimited,usageLimited \
  --to "$MAIN"

codex-goalctl update "$WORKER" --status active
```

Omit layers that are not needed. `create` makes a persisted root with no native
parent or automatic result return. A native subagent remains simpler when the
current session should own the worker and direct external control is
unnecessary. Native waiting can replace the wake only when the coordinator
should remain active.

For a fresh worker with no goal, a watch can also bind to the first goal
it observes. An existing watch follows the goal's creation timestamp.
Codex reports whole seconds, so replacements within a second can look alike.

Choose a budget for the work. Codex can apply a configured maximum when the
budget is omitted. Goalctl uses the default server when it holds the worker.
Setting an active goal there may start work immediately. If the worker
still needs starting after inspection, use
`codex-threadctl wake "$WORKER" --resume`. If creation used a configuration
file, threadctl reuses its remembered supplementary overrides on cold loading;
a loaded worker keeps its settings.

Later edits use the same automatic routing:

```sh
codex-goalctl update "$WORKER" --token-budget 750000
```

After the event, inspect each relevant state separately:

```sh
codex-goalctl get "$WORKER" --json
codex-threadctl inspect "$WORKER"
```

A terminal goal can precede the final response. Retrieve the native result or
observe the worker's turn boundary when that response matters.

## Native Agent Tree

Some native subagent tools identify each member by a canonical task name such as
`/root/reviewer`. Use threadctl to inspect the mapping, then keep the resolved
thread id for read-only operations and condition subjects that require one:

```sh
codex-threadctl agents
WORKER=$(codex-threadctl resolve /root/reviewer)
codex-goalctl get "$WORKER"
```

A scheduled condition can use canonical task names directly and return
attention to the root:

```sh
codex-wakectl add goal /root/reviewer \
  --status complete,blocked,budgetLimited,usageLimited \
  --to /root
```

Start, continue, and assign the child through its native parent workflow.
Current Codex rejects direct external input, context injection, and goal changes
to parent-owned v2 children. Canonical task names remain valid observation
handles, but do not transfer ownership. Use an independent root instead when
direct ferrumctl control is required. Outside the tree, add `--tree THREAD_ID`
when resolving a task name.

## Ongoing Supervision

Repeating milestones can return a coordinator to a long-running worker without
holding the coordinating turn open:

```sh
codex-wakectl add goal "$WORKER" \
  --tokens-used-every 2000000 \
  --max-fires 4 \
  --to "$MAIN"
```

Inspect before deciding whether intervention is useful. An agent correction
can enter current context without pretending to be user input:

```sh
codex-threadctl inspect "$WORKER"
codex-threadctl send "$WORKER" \
  "Apply this constraint to the next cycle and continue."
```

When a checkpoint must stop automatic continuation, goal status and turn
execution must both be controlled:

```sh
codex-goalctl update "$WORKER" --status paused
codex-threadctl interrupt "$WORKER" ACTIVE_TURN_ID --wait

codex-wakectl add stop "$WORKER" --to "$MAIN"
codex-threadctl send "$WORKER" \
  "Answer this checkpoint and stop: QUESTION" --wake
```

After reviewing the response, reactivate the assignment:

```sh
codex-goalctl update "$WORKER" --status active
```

Skip interruption when current inspection already shows the worker idle.
If reactivation does not start work, `wake --resume` can continue from the goal.

## Worker And Reviewer

For a single review turn, stage the worker's goal with `--status paused` as
above. Use this chain in place of the direct watch. Give the reviewer its
question before the worker starts so the event can be brief.

```sh
REVIEWER=$(codex-threadctl create --cwd "$PWD")

codex-threadctl send "$REVIEWER" --from "$MAIN" \
  "When the worker stops, check thread $WORKER and its changes. Report findings or blockers."

codex-wakectl add stop "$REVIEWER" --to "$MAIN"
codex-wakectl add goal "$WORKER" \
  --status complete,blocked,budgetLimited,usageLimited \
  --to "$REVIEWER"

codex-goalctl update "$WORKER" --status active
```

The worker's goal status triggers the review. Its final turn may still be
running. If the review depends on that turn ending, watch the relevant turn
instead. The reviewer's turn ending brings the coordinator back to inspect
the outcome, including a possible interruption or failure.

## Standalone Sessions

Create externally controlled participants as independent roots on one shared
app-server and retain their thread ids:

```sh
WORKER=$(codex-threadctl create --cwd /path/to/project)
codex-threadctl loaded
codex-threadctl status "$WORKER"
```

`codex-goalctl` reuses the default server when it holds the worker. For a worker
on another server, select the same `--endpoint` for goal changes.
