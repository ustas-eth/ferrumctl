---
name: codex-limitctl
description: "Use to check remaining Codex subscription capacity or renewal times, apply a specified percentage threshold, or compare account usage with recent local thread activity. Goal budgets and context space are separate measurements."
---

# Codex Limitctl

## Check current capacity

```sh
codex-limitctl list
codex-limitctl list codex --window 7d
```

Start with the reported limit ids and durations. A percentage describes a
shared account window and can change immediately. It cannot tell you how
many tokens remain. A reset time is the ordinary renewal of that window.

When a threshold is supplied, test it directly. For example, to check for at
least 20 percent remaining in the weekly window, run

```sh
codex-limitctl test codex --window 7d --remaining-at-least 20 --json
```

Exit `0` means the condition holds, `1` means it failed, and `2` means the
check couldn't be made. Preserve that distinction if a window is missing.
Without `--json`, a successful check or a false predicate is silent.

## Explain recent usage

```sh
codex-limitctl usage --since 30d
codex-limitctl history codex --window 7d --since 30d
codex-limitctl activity --since 24h
```

- `usage` gives daily token activity for the signed-in account. Like `list`
  and `test`, it uses a short-lived Codex app-server.
- `history` reconstructs account snapshots from local rollouts. The named
  thread observed the change. Other threads or hosts may have caused it.
- `activity` compares local token counts by thread, model, tier and limit id.
  Input includes cached input. Output includes reasoning. Count each once.

Local history can span accounts. Use it to spot trends and candidates for
closer inspection. Exact cost and each thread's share of quota remain unknown.

## References

- Read `references/limit-semantics.md` for window identity, normalization,
  missing data, freshness, exclusions, and exit status.
- Read `references/usage-history.md` for source scope, rollout reconstruction,
  concurrent snapshots, and token attribution.
- Read `references/coordination-principles.md` when composing capacity with
  goals, thread state, scheduled wakes, or native controls.
- Read `references/host-automation.md` for capacity gates, renewal wakes, and
  scripted or external management.
