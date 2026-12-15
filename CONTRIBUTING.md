# Contributing

Enable the repository hooks once per checkout:

```sh
git config core.hooksPath .githooks
```

Commit headers use `type(scope): description`:

```text
feat(threadctl): make worker progress inspectable
fix(repo): prevent release version downgrades
docs(wakectl): distinguish durable wakes from active polling
```

Use the affected command as the scope. Use `repo` for cross-package work and
`release` for release-only changes. The hook prints the complete type and scope
lists when a message is rejected. Git-generated merge, revert, and autosquash
messages remain valid.

The description should preserve why the change matters: the problem it solves,
the behavior it protects, or the outcome it enables. Do not narrate filenames
or mechanics already visible in the diff. When the reason or tradeoff does not
fit naturally in the header, explain it in the commit body.

Run `./scripts/check.sh` before committing.

Thread configuration also has an opt-in integration test against a real Codex
binary. It uses a temporary Codex home, synthetic skills, and a local mock model;
it does not use account credentials or contact the running app server. This
also tests remembered overrides across restarts and later native model and
permission changes:

```sh
CODEX_THREADCTL_TEST_BINARY=/absolute/path/to/codex \
  PYTHONPATH=packages/codex-threadctl/src \
  python3 -m unittest discover -s packages/codex-threadctl/tests -p 'test_*native.py' -v
```

Scheduled cold recovery has a matching queue-to-delivery check. It tests saved
configuration, an already loaded worker, and automatic goal continuation:

```sh
CODEX_THREADCTL_TEST_BINARY=/absolute/path/to/codex \
  PYTHONPATH=packages/codex-wakectl/src:packages/codex-threadctl/src \
  python3 -m unittest discover -s packages/codex-wakectl/tests -p 'test_*native.py' -v
```

Agent-message IDs also have an opt-in check against the subscription Responses
WebSocket backend. It exercises generated threadctl, wakectl, and memoryctl
items, prewarm continuations, and replay after real compaction using short
synthetic model requests. It leaves running threads untouched and reads
credentials only from the explicitly supplied file:

```sh
CODEX_THREADCTL_TEST_AUTH_FILE=/path/to/codex-home/auth.json \
  PYTHONPATH=packages/codex-threadctl/src \
  python3 -m unittest discover -s packages/codex-threadctl/tests -p 'test_responses_live.py' -v
```

Goal accounting has an isolated real-server check with gated local model
responses. It covers initial assignment, mid-turn assignment and replacement,
automatic routing, budget updates, and native idle continuation without using
account credentials. Standalone mid-turn controls demonstrate the accounting
gap that shared-server routing avoids:

```sh
CODEX_GOALCTL_TEST_BINARY=/absolute/path/to/codex \
  PYTHONPATH=packages/codex-goalctl/src:packages/codex-threadctl/src \
  python3 -m unittest discover -s packages/codex-goalctl/tests -p 'test_*native.py' -v
```

## Publishing Changes

Use a branch and pull request for changes to command behavior, persisted state,
compatibility, package versions, installed skills, or more than one package.
Run the repository checks before review. Squash-merge by default, retain
separate commits only when each remains independently useful, and delete the
branch after merging.

Direct commits to `main` are reserved for small maintenance changes that cannot
affect installed behavior, such as typo fixes, broken links, and repository
housekeeping. When the boundary is unclear, use a pull request.

### Package versions

Each command and its plugin share a version. Bump only packages whose shipped
files change, including skills and generated references. While a package is
at `0.x`, use a patch for fixes and guidance, and a minor version for new
capabilities or breaking changes. Explain any migration in the pull request.

`./scripts/check.sh` checks version increases against the branch point,
compares plugin and package metadata, and verifies each installed command's
`--version`. Run it again after rebasing over another package update.

### GitHub Releases

`main` is the default install source. Publish **one GitHub Release** for each
merge that adds, bumps, or retires a package, even when several packages
change together. Also release standalone upgrade tools that users need to
run. Skip releases for changes confined to tests, repository docs, or
housekeeping.

1. From a clean checkout of the merged commit, review
   `git log --first-parent PREVIOUS_TAG..HEAD`. Run
   `FERRUMCTL_RELEASE_BASE=PREVIOUS_TAG ./scripts/check.sh` to verify the
   changes since that tag. For Codex compatibility changes, also run
   `scripts/codex-smoke.sh`.
2. Lead the notes with what users can do now and any action they need to take.
   Include changed package versions, removals, and a link to the upgrade guide.
   Name the Codex versions tested when compatibility matters.
3. Tag the verified commit `ferrumctl-YYYY-MM-DD` using the UTC publication
   date. Append `.2`, `.3`, and so on for later releases that day. Publish
   the notes on GitHub and verify that Latest points to that commit. Keep
   published tags fixed.

Update local installations separately when needed. See
[Install and upgrade](docs/install-and-upgrade.md#upgrade).
