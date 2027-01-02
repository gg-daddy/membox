# ADR-0012: Optional memory metadata and local-only usage stats

- Status: Accepted
- Date: 2027-01-02
- Related: [v0.2 spec](../specs/v0.2.md); ADR-0004; ADR-0010; ADR-0011

## Context

Magpie memories carry `kind`, `why`, and `sources` plus usage history, while v0.1 stores only `note`, optional `topic`, `pinned`, and `recall_count`. Preserving context helps migration and agent recall, but syncing machine-specific counters or changing brief ranking in v0.2 would make results less predictable and mix local usage with shared content.

## Decision

- Add nullable columns `kind TEXT`, `why TEXT`, and `sources TEXT` (canonical JSON array of strings) to `memories` in both channel databases. Carry the same fields in every `remember`, `pin`, and `forget` event as full resulting metadata snapshots; return them in JSON and MCP memory objects (normalizing null `sources` to `[]` in API output).
- Accept optional metadata on `remember`: CLI `--kind <token>`, `--why <text>`, and repeatable `--source <text>`; MCP `kind` (string), `why` (string), and `sources` (array of strings). Validate byte lengths and characters strictly with existing `invalid parameter: <name>` errors (CLI exit 2, MCP `isError: true`):
  - `kind`: 1–32 bytes matching `[a-z0-9_-]`, any token in that grammar, explicitly including Magpie's `reference` and `preference` (Q10);
  - `why`: 1–500 UTF-8 bytes when non-null;
  - `sources`: 0–10 strings, each 1–300 UTF-8 bytes.
- Metadata is content, not part of the conflict comparison or v0.2 idempotency/equality key. Same effective `note` and `pin` with different `kind`/`why`/`sources` is still an idempotent retry (`unchanged: true`, no new row, no event, and existing metadata remains unchanged) (Q11). Topic evolution inherits omitted metadata from the preceding active row; explicitly supplied values replace the corresponding field (`sources: []` explicitly clears sources). A pin-only update carries the existing metadata snapshot and does not update metadata fields. Concurrent merge/disagreement compares `note` and effective `pin` only. Conflict resolution inherits omitted metadata deterministically as specified in ADR-0011.
- Add a local-only table in each channel DB:
  ```sql
  CREATE TABLE IF NOT EXISTS usage (
    memory_id TEXT PRIMARY KEY,
    hit_count INTEGER NOT NULL DEFAULT 0,
    last_used_at INTEGER
  );
  ```
  `recall` increments `hit_count` and sets `last_used_at` (Unix ms from `std.sys.Clock`) in its write transaction for returned memory rows. `usage` is machine-local usage telemetry, not the local memory channel: it exists alongside shared rows too. It is never written to any `.jsonl`, never copied by sync, and is not included in memory export objects.
- Keep `brief` signal driven by `recall_count + version-chain depth` exactly as in ADR-0004 (Q12). `hit_count` never enters v0.2 brief ranking. `recall_count` keeps its v0.1 behavior (incremented when returned by `recall` and on topic evolution); ADR-0011 specifies how `recall_count` and `usage` survive replay.

## Consequences

- Magpie migration can preserve `kind`, `why`, and source attribution, and local usage history can be imported without altering v0.2 brief order.
- New validation errors are explicit and uniform. Event payload and `memories` schema grow modestly in both channels.
- `usage` rows are operational state, so replay code must copy and restore them rather than treating them as event-derived projection state.
