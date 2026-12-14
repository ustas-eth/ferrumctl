---
name: codex-wakectl
description: "Use to schedule a wake for yourself in Codex or another Codex thread by time, goal status or usage, turn completion, or a command succeeding. Also use to check or cancel scheduled jobs and manage the runner. For a short wait in this turn, poll the live handle directly."
---

# Codex Wakectl

Use `codex-wakectl add` when a Codex thread should regain attention even after
the caller stops. Save the returned job id. A runner must process the queue.

- To wake yourself, target `"$CODEX_THREAD_ID"` and end your turn. The default
  wake waits for the **recipient** to stop. You can keep working after
  scheduling for someone else.
- To stay in this turn and wait on a live process or subagent, poll its native
  handle. `codex-wakectl wait` is for scripts or controllers that need an exit status
  from a condition such as `wait stop WORKER --max-wait 30m`. It blocks the
  caller and creates no wake.
- For an immediate message, use native input or the thread control skill if
  available.

## Pick the condition

```sh
codex-wakectl add time --after 30m --to "$CODEX_THREAD_ID"
codex-wakectl add goal WORKER --status complete,blocked,budgetLimited,usageLimited --to COORDINATOR
codex-wakectl add goal WORKER --tokens-used-every 2000000 --max-fires 4 --to COORDINATOR
codex-wakectl add stop WORKER --turn TURN_ID --to COORDINATOR
codex-wakectl add cmd --to WORKER -- test -f done.txt
```

Use a **goal** watch for one assignment. Bind it after assignment because
replacements within the same second can look alike. Use a
**stop** watch when the final response matters. Without `--turn` it observes a
later completion. Pin the turn id if it may already have finished.

Use thread ids or canonical task names such as `/root/reviewer`. Names resolve
once in the tree of `CODEX_THREAD_ID` or `--tree THREAD_ID`. A parent-owned
child can be watched. Send the wake to `/root` or an independent thread.

The runner repeats command checks in the saved directory and discards output.
Use a cheap, repeatable check whose success persists until handled. For a
long-running process, arrange for the process to leave a durable result. If a
broken check could strand you, schedule a separate time wake to investigate.
Keep both ids and cancel the unused job once handled.

## Decide what the recipient needs

By default a short agent message names the condition and job/fire number.
The recipient continues its own conversation. Leave instructions in that
context. Delivery can be late or duplicated.

- A loaded recipient with no turn running, including one stopped in
  `systemError`, gets an empty turn. Use `--notify-active` if a busy recipient
  should see the event during its current work.
- An unloaded recipient stays pending. Add `--resume` for an event if this
  server should load the thread. That can continue an active goal immediately.
  Cold loads reuse threadctl's remembered overrides. Use `--config-file FILE`
  for a job-specific snapshot or `--no-recovery` to bypass the record.
- Use `--input MESSAGE` only for deliberate user-role instructions that remain
  valid later. Name the sender if the reader could mistake them for human
  input. Positional message text also selects user input. This path requires
  a loaded, stopped recipient.

## Verify delivery

```sh
codex-wakectl show JOB_ID
codex-wakectl list --to THREAD_ID
codex-wakectl cancel JOB_ID
```

`show` includes finished jobs. Use `--json` for structured details. Event
injection and turn start are separate. Check the recorded delivery mode and
read any result through a native handle, history, or a shared artifact.
An `uncertain` job stops retrying. Check the target before scheduling again.

The queue is shared by the host user. Check ownership before canceling.
`run` processes ready jobs across the queue. Check the existing runner before
setting one up with `codex-wakectl systemd install --interval 30s`.

## References

- Read `references/runtime-semantics.md` for condition matching, goal identity,
  stop cursors, repeats, delivery outcomes, leases, and SQLite state.
- Read `references/restricted-operations.md` when a worker needs scheduling
  access without control of the shared queue or arbitrary host predicates.
- Read `references/coordination-practices.md` when choosing native polling,
  synchronous waiting, event wakes, explicit input, resume, custom watchers,
  recovery deadlines, or result channels.
- Read `references/troubleshooting.md` when a job remains pending, fails, or
  becomes uncertain.
- Read `references/coordination-principles.md` when composing wakes with native
  controls, goals, thread inspection, or streams.
- Read `references/worker-workflows.md` for self-management, worker supervision,
  and reviewer chains.
- Read `references/peer-workflows.md` for deferred handoff and peer attention.
- Read `references/host-automation.md` for queue runners, host predicates,
  capacity gates, and external managers.
