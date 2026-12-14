---
name: codex-threadctl
description: "Use to create or configure independent Codex workers, find a thread id, inspect progress, context or earlier messages, or message, wake or interrupt a thread now. Accepts a thread id or a task name like /root/reviewer. Prefer native controls for a child you own when they cover the request."
---

# Codex Threadctl

Use `codex-threadctl` on the shared Codex app-server (`unix://` by default).
Choose the operation by what the recipient should receive.

| Intent | Command |
| --- | --- |
| Send a report, request, question or correction as an agent | `send THREAD_ID "TEXT"` |
| Also start work if the recipient is stopped | `send THREAD_ID "TEXT" --wake` |
| Continue from existing context without a message | `wake THREAD_ID` |
| Deliberately supply user input to a stopped thread | `input THREAD_ID "TEXT"` |
| Steer user input into an exact active turn | `input THREAD_ID "TEXT" --turn TURN_ID` |
| Stop a specific turn and wait for it to end | `interrupt THREAD_ID TURN_ID --wait` |

**Use `send` for ordinary communication in either direction.** Include the
substantive message directly. For long text, use `--stdin`. Inside Codex the
author defaults to `CODEX_THREAD_ID`. From another harness or a host process,
pass your own stable `--from` identity even if you inherited a Codex id.

Plain `send` adds agent context without starting a turn. Acceptance says
nothing about when the model will see it. For a durable shared exchange with
ordered entries and reader acknowledgements, use a stream if available.

`input` becomes a user message and can frame future work across compactions.
Identify the sender when relaying instructions. Use this deliberately to
renew the framing of ongoing work when earlier instructions no longer fit.
Neither an author label nor a change of sender grants new authority.

## Inspect before intervening

```sh
codex-threadctl list --limit 10
codex-threadctl search "decision text" --limit 5
codex-threadctl status THREAD_ID
codex-threadctl inspect THREAD_ID --brief
codex-threadctl items THREAD_ID --limit 10
codex-threadctl messages THREAD_ID --limit 5
codex-threadctl message THREAD_ID TURN_ID ITEM_ID
```

- `status` checks live state. `inspect` adds goal progress, recent turns, and
  local rollout observations. Check their ages. Drop `--brief` for tool activity.
  A stopped turn can still have an active goal.
- `items` includes commands and compactions. `messages` previews conversation
  text. Use both ids from a preview to open one message. For a range use
  `--after TURN_ID ITEM_ID` and page forward. `--limit 0` selects the entire
  interval. Active-turn locators can change. `messages --json` includes full text.
- `agents` lists the native tree. `resolve /root/reviewer` returns the stable id
  for another tool or later use. `CODEX_THREAD_ID` scopes task names to a tree.
  Otherwise pass `--tree THREAD_ID`. A resolved parent-owned v2 child still
  requires native parent control.

## Create a directly controlled worker

```sh
WORKER=$(codex-threadctl create --cwd "$PWD")
codex-threadctl send "$WORKER" "Review the parser and report findings." --wake
```

`create` returns an independent root id without starting a turn. Keep it for
follow-up. Read the result from the thread or agree on a reporting channel.
There is no native parent handle or automatic return.

The server supplies defaults. Select a model id with `--model`, an effort with
`--effort`, and a different provider only when needed. A native agent role
doesn't select the model here. For settings such as skills or context size,
pass caller-local TOML with `--config-file`. Explicit flags win.

Choose access for the assignment. `--permission-profile` names a filesystem
and network policy. `--approval-policy never` avoids approval waits without
granting access. Unrestricted access requires authorization for this worker.
Use `create --json` to check the returned settings and instruction sources.

## Continue or recover work

- If already active, `wake` leaves work running. If `idle` or stopped in
  `systemError`, it requests an empty turn. Check the outcome of that turn.
- `notLoaded` describes this server. Use `wake THREAD_ID --resume` or
  `send THREAD_ID "TEXT" --wake --resume` when it should load the thread.
  Loading alone can continue an active goal before new text arrives.
- Use `--json` for exact outcomes and ids. If the message was accepted but
  the wake failed, inspect before retrying **only the wake**. An uncertain
  submission may already have taken effect. Check actual delivery for user
  input too, since another turn can start concurrently.

For a cold load, threadctl reuses remembered overrides alongside Codex's
persisted selections. `recovery THREAD_ID` shows the saved keys. A native TUI
resume uses Codex's own settings. For a loaded worker use `configure` for
supported subsequent-turn changes.

For later attention, use scheduling if available. For a tracked terminal use
`terminals`, then `terminate-terminal` with both ids from that fresh listing.
Neither termination nor interruption pauses a goal.

## References

- Read `references/lifecycle-control.md` for configuration, cold loading,
  exact delivery outcomes, compatibility commands, or ambiguous recovery.
- Read `references/recovery-settings.md` for remembered overrides, precedence,
  state locations, changing endpoints, or recovery without the original file.
- Read `references/permission-profiles.md` for named policies, precedence, or
  unexpected access and missing worker instructions.
- Read `references/restricted-operations.md` when a worker needs one-way
  reporting or selected operations without general thread or store access.
- Read `references/observation-semantics.md` for freshness, timestamps, context
  usage, and mixed-source inspection.
- Read `references/materialized-history.md` for exact ranges, pagination, and
  mutable message locators; `references/agent-trees.md` for native ownership or
  task-name reuse.
- Read `references/worker-workflows.md` for sustained supervision;
  `references/peer-workflows.md` for durable discussion;
  `references/host-automation.md` for external managers;
  `references/coordination-principles.md` for cross-tool boundaries.
