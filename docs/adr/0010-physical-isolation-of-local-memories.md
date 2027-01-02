# ADR-0010: Physical isolation of local memories

- Status: Accepted
- Date: 2027-01-02
- Related: [v0.2 spec](../specs/v0.2.md); ADR-0002; ADR-0004; ADR-0008

## Context

Machine-specific memories must never be copied when v0.3 sync exchanges shared event logs. A `local` flag inside the shared database or shared JSONL logs would require every exporter and sync implementation to filter correctly forever, and one missed filter would leak private content. Local memories also need to coexist with shared rules on the same `(scope, topic)` without overwriting them.

## Decision

- Maintain two physically separate channels under `<data>` (the directory of the resolved `--db`/`MEMBOX_DB`/default DB):
  - **Shared channel**: `membox.db` and `events/<machine-id>/<YYYY-MM>.jsonl`. This machine writes only its own machine directory in shared logs.
  - **Local channel**: `local/membox-local.db`, `local/events/<YYYY-MM>.jsonl`, and `local/backups/`. Nothing under `local/` is copied for sync or export by default. Both channels use schema version 2, `0700` directories, and `0600` files.
- Write to the local channel when `remember --local` / MCP `local: true` is passed, or when the repository identity is a machine-local path identity (ADR-0008 step 4), even if the caller did not pass `--local`. `scope` (`repo` vs `global`) and channel (`shared` vs `local`) are orthogonal: a global-scope memory may be local. A local write stores all memory, event, sequence, outbox, and local-backup data only under `local/`; it may read or initialize the shared `<data>/machine-id` metadata file, but never opens `membox.db` for write or writes `events/`.
- Never write a local memory row, its text, or a local-channel event to `membox.db` or `events/`. Machine-local path scopes never write shared events.
- Active-topic uniqueness applies independently per channel (`(scope, topic)`), so one shared active memory and one local active memory may share a topic.
- `brief` and `recall` merge shared and local candidates. Human text marks local items by appending ` [local]` to the scope column; JSON and MCP items carry `"local": true` (and `false` for shared items) plus `status`. Base ADR-0004 tier ordering and byte budget remain, subject to ADR-0011 conflict placement and deterministic placement of a local topic item immediately after its matching shared topic item in the same tier.
- `recall` searches shared + local by default and accepts optional `--local-only` on CLI or `local_only: true` on MCP `recall` to search only the local channel. Repository scope filtering stays v0.1 inside selected channels: `scope = all` means current resolved repo + `global`, never every repository on the machine.
- Target precedence for `forget` and `history`:
  - list number selects the exact row/channel from the resolved project's current brief;
  - `mb_` ID checks shared, then local;
  - topic checks shared current-repo, shared global, local current-repo, then local global; by topic a shared target wins over a local target whenever present. A topic target matching a channel's conflict selects all current conflict heads in that channel for resolution/inspection; an ID or list number selects only the targeted item.
  `forget` and `history` results always state the affected/selected channel (`channel: shared` or `channel: local` in human text and `"channel": "shared"|"local"` in JSON/MCP).
- Non-summary `export` excludes local rows unless `--include-local` is passed. `export --summary` always excludes local rows, even with `--include-local`. Future sync copies only shared `events/`, never `local/`.
- `replay` rebuilds each index only from its own channel's logs (`events/` for shared, `local/events/` for local). A `channel = "local"` event found in shared `events/` is a `doctor` error, is skipped by replay, and is never imported into either index from that wrong log. `doctor` also verifies that shared and local DB/log paths are distinct.

## Consequences

- Sync and log backup can copy shared `events/` wholesale without inspecting note text or filtering local flags. Tests can prove non-interference by searching shared SQLite and JSONL bytes for local canary notes.
- Reads merge two databases and two independent namespaces; merge order and target precedence must remain deterministic.
- `recall_count` and `usage` in either DB are machine-local runtime data and never cause local content to be written into shared logs.
