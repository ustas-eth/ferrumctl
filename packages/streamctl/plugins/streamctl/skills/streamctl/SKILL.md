---
name: streamctl
description: "Use when agents or scripts need a shared conversation they can return to, with ordered entries and a separate read position for each participant. For a one-off message, use the recipient’s normal channel."
---

# Streamctl

Use one stream for the exchange. Keep its id where every participant can
find it later. The default database is shared by the current host user.
If the exchange uses `--state PATH`, use that same database throughout.
Only `create` initializes a database. Check the path and access if a
stream appears to be missing.

## Publish

```sh
STREAM=$(streamctl create --label "design review")
POSITION=$(streamctl append "$STREAM" \
  "I reproduced the race. I’ll check transaction scope. Can you test cancellation?")
```

Use `--reply-to POSITION` to link an answer within the same sequence.
Entries are immutable. Keep large artifacts in files and reference them.
If an append times out, read from the last known position and check whether
the entry committed before retrying.

Inside Codex, `CODEX_THREAD_ID` supplies your author and reader labels.
From a script or another harness, pass your own stable `--author` on append
and `--reader` on list and ack. An inherited id may belong to the launcher.
These labels are unauthenticated. Reuse a reader only to continue its cursor.

## Read and acknowledge

```sh
streamctl list "$STREAM" --json
```

Read in order, including your own entries. After processing the whole batch,
acknowledge the non-null `.lastPosition` from that result.

```sh
streamctl ack "$STREAM" --through LAST_POSITION
```

- Acknowledgement covers **every** earlier entry. A notice or the stream's
  `.tailPosition` can be ahead of what you read.
- The default batch holds 20 entries. If more remain, list again after
  acknowledging. An empty batch needs no action.
- Use `list --after POSITION` for a one-off read beyond a known position. It
  leaves reader cursors alone. `--limit 0` reads the entire selected range.

## Get a peer's attention

Appending stores the entry. Use a direct channel when seeing it now would
change a peer’s next step. Announce the latest committed position once.
A read acknowledgement needs no reply.

If the threadctl skill is available and the Codex peer accepts direct input,
send a short notice. Add `--wake` if an idle peer needs to act.

```sh
codex-threadctl send "$PEER" "Stream $STREAM advanced through $POSITION."
```

For a parent-owned Codex v2 child, use the native parent channel. Whatever
the delivery path, return to the stream at natural checkpoints. A missed or
duplicate notice leaves the saved reader position intact.

## References

Routine append, list, acknowledge, and notification operations need no further
reference.

- Read `references/stream-semantics.md` when reasoning about concurrency,
  identity continuity, custom state, or an ambiguous failure.
- Read `references/restricted-operations.md` when publication must be exposed
  without access to other entries or the underlying database.
- Read `references/coordination-principles.md` when designing a workflow across
  multiple ferrumctl state or control surfaces.
- Read `references/peer-workflows.md` when setting up sustained collaboration,
  checkpoint cadence, or a deferred handoff.
