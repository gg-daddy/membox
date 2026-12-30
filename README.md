# membox

One brain for all your coding agents — zero setup, zero bloat, zero stale junk.

`membox` is a single-binary local shared memory CLI and stdio MCP server for coding agents, written in Blood. OpenCode, Pi, Claude Code, Codex and Cursor read and write the same local memory, so a lesson learned in one agent is available to the others.

Status: v0.1 specification. See [PRD.md](PRD.md) for the full product definition.

## Ideas

- Zero config: the first run creates `~/.local/share/membox/membox.db` (or `$MEMBOX_DB`) and detects the current repo from the git root.
- Four actions: brief, remember, recall, forget.
- Writing to the same `(scope, topic)` automatically supersedes the previous active memory and keeps the version chain.
- Optional TTL; expired, superseded and forgotten memories never show up in brief or default recall.
- `verify.Model` checks the core state-machine invariants.

## CLI

```sh
membox
membox remember "Deploy from the release branch only." --topic deploy-branch
membox remember "Write commit messages in English." --global
membox recall "deploy"
membox forget mb_8c1d2e3f4a5b6c7d
membox history deploy-branch
membox mcp
```

All commands accept `--json`.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `brief` | Byte-budgeted brief of active repo and global memories, meant for session start |
| `remember` | Create a memory, or evolve the active memory with the same topic |
| `recall` | Bounded keyword search, Chinese supported |
| `forget` | Soft-delete a memory by id |

## Build

```sh
blood check && blood lint && blood test
blood build
```

Requires Blood v0.0.27.
