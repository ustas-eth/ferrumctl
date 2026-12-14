<!-- Generated from packages/codex-goalctl/docs/goal-lifecycle.md. Do not edit directly. Run `python3 scripts/sync-skill-references.py`. -->

# Goal Lifecycle

This reference describes how `codex-goalctl` changes persisted Codex thread
goals.

## Goal State

A goal belongs to a Codex thread. The app-server stores the objective, status,
optional token budget, and usage counters such as elapsed time and tokens used.
Goal token counters are separate from context-window usage. Codex counts
non-cached input plus output toward a goal token budget. A change to the
budget sets the cumulative allowance. With 40,000 tokens used, setting a
50,000-token budget leaves 10,000. Elapsed time is a counter only.

Codex can enforce `goals.max_goal_token_budget`. The server applies that
maximum when creating a goal without a budget or clearing an explicit budget.
It rejects larger values. Check the returned `goal.tokenBudget` with
`--json`. A null value means the goal has no token cap.

`codex-goalctl` does not decide task progress. It asks the app-server to read,
set, or clear goal fields; a running thread may later update its own goal state
through Codex.

Goal writes leave the conversation's instructions in place. See
[Goals And Conversation Framing](https://github.com/ustas-eth/ferrumctl/blob/main/docs/coordination-principles.md#goals-and-conversation-framing)
for anchoring ongoing work after assignment changes or situational steering.

Valid statuses are:

- `active`
- `paused`
- `blocked`
- `budgetLimited`
- `usageLimited`
- `complete`

Objectives are trimmed, must be non-empty, and are limited to 4000 characters.
Use `-` as the objective argument to read goal text from stdin.

## Primitives

Read the current goal. Text output is `STATUS<TAB>OBJECTIVE`; `--json` prints
the full goal object.

```sh
codex-goalctl get THREAD_ID
```

If no goal exists, text output prints `no goal` to stderr and exits non-zero.
JSON output prints `"goal": null` and exits successfully.

Edit a goal in place. Only supplied fields are sent.

```sh
codex-goalctl update THREAD_ID "same goal, new wording"
codex-goalctl update THREAD_ID --status paused
codex-goalctl update THREAD_ID --token-budget 50000
codex-goalctl update THREAD_ID --clear-token-budget
```

An update keeps the current assignment and its counters. Supplying an
objective when no goal exists creates one, active by default. A change to
status or budget alone requires an existing goal.

Changing status to `paused` prevents the goal from remaining active, but it is
not a turn-interrupt request. A turn already in progress may need separate live
control before a blocking checkpoint.

Start a fresh goal.

```sh
codex-goalctl replace THREAD_ID "new objective"
codex-goalctl replace THREAD_ID "new objective" --token-budget 50000
```

`replace` resets counters in two requests. A successful clear takes effect
even if the server then rejects the new budget or objective. A timeout may
also leave a successful write unconfirmed. Read the current goal on the same
server before retrying. Repeating `replace` can erase intervening progress.

Goal writes have no compare-and-swap guard. Concurrent changes are
last-writer-wins, and another process can observe the cleared state during
`replace`. Use one writer for a thread goal when possible.

`replace` defaults the new status to `active` unless `--status` is supplied.

Clear the goal. This removes the persisted goal state; it does not affect the
thread transcript or running process.

```sh
codex-goalctl clear THREAD_ID
```
