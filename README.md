# membox

One brain for all your coding agents — zero setup, zero bloat, zero stale junk.

`membox` is a single-binary local shared memory CLI and stdio MCP server for coding agents, written in Blood. OpenCode, Pi, Claude Code, Codex and Cursor read and write the same local memory.

Status: v0.1 specification. See [PRD.md](PRD.md) for the full product definition.

## The first 60 seconds

```sh
membox connect
```

`membox connect` finds the coding agents installed on your machine, backs up their config files, registers `membox mcp`, and offers to add one line telling each agent to call `brief` at session start. Use `--dry-run` to preview and `--yes` to skip prompts.

There is no `init` step. The database is created on first use at `~/.local/share/membox/membox.db` (or `$MEMBOX_DB`).

## The opening brief

```sh
membox
```

```text
membox   repo: membox   +  global

 #  topic              note                                              source        age
 1  * release-process  Tag releases only from main after CI is green.     opencode      12d
 2    deploy-branch    Deploy from the release branch only.               claude-code   2d
 3    test-db          Local tests need Postgres on port 5433.            codex         5h

 global
 4  * commit-style     Write commit messages in English.                  codex         9d

* = pinned    4 active memories
Topics in use: release-process, deploy-branch, test-db, commit-style
```

Pinned rules come first, then topic rules ranked by use, then recent loose notes.

## Everyday commands

```sh
membox remember "Deploy from the release branch only." --topic deploy-branch
membox remember "Tag releases only from main after CI is green." --topic release-process --pin
membox recall "release"
membox forget test-db
membox history deploy-branch
membox history 2
membox mcp
```

- A memory is a `note` plus an optional `topic`.
- Writing to the same topic replaces the previous memory and keeps its history.
- Writing without a topic, or with a new topic, shows similar existing topics so agents reuse one shared name.
- `forget` and `history` accept a topic, a list number, or an internal id.
- All commands accept `--json`.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `brief` | Byte-budgeted opening brief of the most important repo and global memories |
| `remember` | Create a memory or evolve the one with the same topic; reports similar existing topics |
| `recall` | Bounded keyword search, Chinese supported |
| `forget` | Soft-delete a memory by topic, list number, or id |

## Build

```sh
blood check && blood lint && blood test
blood build
```

Requires Blood v0.0.27.
