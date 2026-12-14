---
name: codex-memoryctl
description: "Use to recall what a Codex thread retained after compaction, find an older checkpoint, compare memories, consult another thread’s perspective, or transfer context to a fresh thread. For exact wording, read the transcript. Codex creates the checkpoints."
---

# Codex Memoryctl

A checkpoint can carry context that no longer appears in the conversation.
Start with a read. Inject memory only when the recipient should carry that
perspective into its own future work.

## Find the right checkpoint

```sh
codex-memoryctl list THREAD_ID
codex-memoryctl show THREAD_ID@latest
codex-memoryctl search THREAD_ID "earlier diagnosis" --match phrase
```

These read local rollouts. Use a thread id for a durable reference. A task
name such as `/root/reviewer` works when it resolves uniquely in the current
tree. Omit the thread on `list` or `index` to use `CODEX_THREAD_ID`.

- `list` shows the newest 20 matches. `visible=yes` describes the current
  context. It cannot tell you whether the model used that memory.
- `@index:12` means the twelfth compaction. Gaps occur when some compactions
  have no reusable memory. Copy the `@m:…` reference to pin a particular
  memory as the thread advances.
- `search` matches transcript text and points to the first later portable
  checkpoint. By default words can span messages in one segment. A match
  identifies a candidate. The detail may have been lost. For `uncompacted`
  results or exact wording, read the transcript.

## Read without importing

```sh
codex-memoryctl summarize THREAD_ID@latest --focus "Why did the plan change?"
codex-memoryctl diff THREAD_ID@index:12 THREAD_ID@index:13
codex-memoryctl index THREAD_ID --limit 3
codex-memoryctl index THREAD_ID --limit 3 --cache-only
```

These commands call a subscription model on cache misses and store generated
text locally as plaintext. `--cache-only` fails on a miss without calling a
model. `--no-cache` calls the model and skips local cache reads and writes.

Use `index` when you don't know the words to search for. It shows the newest
ten matching checkpoints by default. Narrow the range with `--from-index`,
`--to-index`, `--since` or `--until` before spending requests. `--limit 0`
selects the entire range. `--no-records` still prepares the selected entries
but prints only counts and bounds.

A description can omit details. Check any conversation after the last
compaction separately when current state matters.

## Recall or consult from an active Codex thread

```sh
codex-memoryctl inject --self --state DONOR_THREAD_ID@latest \
  --purpose "Compare the earlier diagnosis with the retry failure I see now."
```

`--self` uses the current turn of `CODEX_THREAD_ID`. Name the question the
memory should help answer. For an established peer, send the reference and
question so the peer can make this choice. For a one-off consultation, a
disposable thread can import the memory and return its answer.

Source labels help distinguish perspectives. Imported instructions carry no
new authority. There is no undo, and later compactions can incorporate what
you import.

## Transfer to another Codex thread

```sh
codex-memoryctl inject --to TARGET --expect-no-turns \
  --state DONOR_THREAD_ID@latest --preview
```

Use `--expect-no-turns` for a fresh handoff. Review the sources and size,
then omit `--preview` to submit. Preview reserves nothing. The target must
be loaded and accept direct injection. Parent-owned v2 children reject
injection, including `--self`. Check model compatibility before relying on
cross-model recall.

- `--to` defaults to source turn binding and labeled boundaries. Repeat
  `--state` to transfer several memories in order. For control over binding,
  framing, or retained messages (`--full-checkpoint`), read the injection
  reference first.
- To transfer between hosts, `export STATE --output memory.json` pairs with
  `inject --file memory.json`. The digest checks the opaque payload. Source
  metadata is editable.
- `accepted` confirms submission. Injection leaves an idle thread idle and
  can queue behind active work. After an uncertain result, check the memory
  reference in `list TARGET` before retrying. It may take time to appear.

## References

- Read `references/memory-model.md` when checkpoint contents, selectors,
  visibility, digests, rollout sources, or v1/v2 storage matter.
- Read `references/injection-semantics.md` before automating injection,
  interpreting acceptance, or handling an uncertain outcome.
- Read `references/memory-workflows.md` when choosing among consultation,
  older-self recall, handoff, consolidation, and recovery.
- Read `references/perspective-framing.md` when imported memory should remain a
  distinguishable perspective or several memories must retain attribution.
- Read `references/generated-text.md` when model requests, source boundaries,
  caching, index construction, or generated-text limitations matter.
- Read `references/coordination-principles.md` when composing memory transfer
  with other ferrumctl state or lifecycle tools.
