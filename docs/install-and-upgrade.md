# Install And Upgrade

This guide covers command installation, optional coding-agent skills, shared
app-server setup, and updates from an existing checkout.

## Install Commands

Use Codex 0.169.0 or later for the Codex-specific commands.

Clone the repository for the current commands and skills on `main`.

```sh
git clone https://github.com/ustas-eth/ferrumctl
cd ferrumctl
```

To pin a [release](https://github.com/ustas-eth/ferrumctl/releases), run
`git switch --detach TAG` with its tag before installing. Each tag identifies
the whole checkout. Individual commands report their own package versions.

Install one or more Python commands with `uv`:

```sh
uv tool install ./packages/codex-goalctl
uv tool install ./packages/codex-limitctl
uv tool install ./packages/codex-memoryctl
uv tool install ./packages/streamctl
uv tool install ./packages/codex-threadctl
uv tool install ./packages/codex-wakectl
```

Each package can be installed independently.

## Install Codex Skills

For `main`, add the GitHub marketplace once.

```sh
codex plugin marketplace add ustas-eth/ferrumctl
```

For a pinned installation, register the checkout instead. Run
`codex plugin marketplace add "$PWD"` from the repository root and keep that
directory in place. To switch sources, first remove the old registration
with `codex plugin marketplace remove ferrumctl`.

Install the skills for the commands you use.

```sh
codex plugin add codex-goalctl@ferrumctl
codex plugin add codex-limitctl@ferrumctl
codex plugin add codex-memoryctl@ferrumctl
codex plugin add streamctl@ferrumctl
codex plugin add codex-threadctl@ferrumctl
codex plugin add codex-wakectl@ferrumctl
```

If a shared app-server was already running, restart it after the first plugin
install or use the repository update helper below to refresh its plugin cache.
Existing sessions rebuild their model-visible skill list after a context
refresh such as compaction.

## Install Claude Code Skills

The same skill directories can be installed in Claude Code. From the checkout,
copy each skill you need, including its references:

```sh
mkdir -p ~/.claude/skills
cp -R packages/codex-threadctl/plugins/codex-threadctl/skills/codex-threadctl ~/.claude/skills/
```

Repeat for the other installed commands, or use `.claude/skills/` in a project
for project-local availability. Copy updated directories again after upgrading.
SDK-created sessions must enable the corresponding settings source: `user` for
personal skills or `project` for project skills. See
[Claude Code skill locations](https://code.claude.com/docs/en/skills#choose-where-skills-load).

The commands must also be installed and accessible from Claude's shell.
Codex-prefixed commands still operate on Codex threads and account state;
`streamctl` works across harnesses.

## Shared App Server

`codex-threadctl` live control, `codex-wakectl` delivery, and
`codex-memoryctl` injection require the target sessions to be loaded on the
same app-server endpoint:

```sh
codex app-server --listen unix://
codex --remote unix://
codex-threadctl loaded
```

Keep the app-server process running while those sessions need live control.
`codex-goalctl` reuses the default server when it holds the target, otherwise
using a short-lived process for persisted state. Select `--endpoint` for a
worker on another server. `codex-limitctl` uses a short-lived process.
`streamctl` uses local files. Memory discovery and export
also use local files; only memory injection needs the shared server.

The `codex-wakectl` systemd timer checks the default queue at a fixed interval:

```sh
codex-wakectl systemd install --interval 30s
```

See [codex-wakectl runtime semantics](../packages/codex-wakectl/docs/runtime-semantics.md)
for custom state files, runner behavior, and delivery limits.

## Upgrade

Update `main` with `git pull --ff-only`. To move to another pinned release,
run `git fetch --tags origin` and `git switch --detach TAG` instead.
Reinstall the commands you use.

```sh
for package in codex-goalctl codex-limitctl codex-memoryctl streamctl codex-threadctl codex-wakectl; do
  uv tool install --reinstall "./packages/$package"
done
```

For the GitHub marketplace, run `codex plugin marketplace upgrade ferrumctl`.
A local marketplace already follows the checkout. In both cases, reinstall
each plugin you use.

```sh
codex plugin add codex-threadctl@ferrumctl
```

For a persistent app-server at `unix://`, the repository helper can reinstall
all commands and refresh all plugins while the server keeps running:

```sh
uv run scripts/update-local.py
```

Use `--reload-threads` when newly enabled plugins must become available to
existing loaded sessions. Model-visible skill instructions still update when a
thread next rebuilds its context.

## Check A Codex Upgrade

Ferrumctl depends on Codex app-server methods and local rollout formats. After
upgrading Codex, run the isolated compatibility check before relying on the
tools in long-running work:

```sh
scripts/codex-smoke.sh
```

The check uses temporary Codex and state directories, starts its own
app-server, and removes its temporary data when finished.

## Older Installations

If an older thread reports a `persisted-item lookup` error after an upgrade,
see [Repair legacy response item IDs](repair-response-item-ids.md). Retained
history needs a separate repair; reinstalling commands does not rewrite it.

`codex-readcov` has been retired; its source remains in Git history. The update
helper installs the current suite but leaves earlier installations in place.
Remove its command and plugin when they are no longer needed:

```sh
cargo uninstall codex-readcov
codex plugin remove codex-readcov@ferrumctl
```

`streamctl` replaced the earlier `codex-streamctl` package name. After
installing `streamctl`, remove the old command and plugin:

```sh
uv tool uninstall codex-streamctl
codex plugin remove codex-streamctl@ferrumctl
```
