# codex-threadctl

Start a Codex worker in the background, check what it did, and come back to
any earlier answer. The worker gets its own thread id. Another agent or a
shell script can use that id to pick up supervision later.

## Install

From the ferrumctl repository root, run `uv tool install ./packages/codex-threadctl`.
From this package directory, run `uv tool install .`.

## Try it

Keep a Codex app-server running in one terminal. If you already have one at
`unix://`, use it.

```sh
codex app-server --listen unix://
```

In a second terminal, change to the project directory. This example creates
an independent worker and asks for a review. Use a sender label in a shell.
Inside Codex, `send` defaults to the calling thread's id.

```sh
WORKER=$(codex-threadctl create --cwd "$PWD")
codex-threadctl send "$WORKER" "Review the latest changes and report findings." --from coordinator --wake
codex-threadctl inspect "$WORKER" --brief
```

`create` prints the thread id and leaves the worker stopped. `send` delivers an
agent message. Adding `--wake` asks a stopped worker to act on it. The worker
keeps its answer in its own conversation. Open a Codex terminal on that server
with `codex --remote unix://` or read the conversation from the command line.

```sh
codex-threadctl messages "$WORKER" --limit 5
codex-threadctl message "$WORKER" TURN_ID ITEM_ID
```

The preview shows both ids needed for a full answer. To find a worker again,
use `codex-threadctl list` or `codex-threadctl search "decision text"`.

## Choose how the worker runs

The app-server supplies defaults. To choose a different model, pass its id
with `--model` and select `--effort` if needed. For a worker authorized to edit
the workspace without waiting for approvals, use this creation command.

```sh
WORKER=$(codex-threadctl create --cwd "$PWD" --approval-policy never --sandbox workspace-write)
```

Use `--permission-profile NAME` for an existing filesystem and network policy.
For settings such as skill selection or context size, pass `--config-file FILE`
with Codex TOML. Explicit flags win. Use `create --json` to see the settings
returned by the server.

## Continue work

```sh
codex-threadctl status "$WORKER"
codex-threadctl wake "$WORKER" --resume
```

`wake` continues from existing context without adding a message. An active
worker keeps running. `--resume` permits loading a stored thread on this
server, which can continue an active goal immediately. Threadctl reuses
remembered configuration overrides during that load.

Native subagents have their own ownership rules. `agents` lists a tree and
`inspect /root/reviewer` reads a member's work. Control a parent-owned v2 child
through its parent. Create an independent worker when several callers need
direct control.

## More detail

- [Thread control, configuration and delivery outcomes](docs/lifecycle-control.md)
- [Remembered settings on resume](docs/recovery-settings.md)
- [Permission profiles](docs/permission-profiles.md)
- [Thread status, goal and context readings](docs/observation-semantics.md)
- [Messages, activities and history ranges](docs/materialized-history.md)
- [Native agent trees](docs/agent-trees.md)

## Codex Skill

Install the optional skill when Codex should know when to use this command:

```sh
codex plugin marketplace add ustas-eth/ferrumctl
codex plugin add codex-threadctl@ferrumctl
```

The skill lives at `plugins/codex-threadctl/skills/codex-threadctl/SKILL.md`.
