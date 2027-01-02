# ADR-0004: Brief ordering, byte budget, numbering and target resolution

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §2, §7.3, §8, §9.3, §10.1

## Context

The revised PRD contains three underspecified areas: tier-vs-scope ordering, how to treat an item that does not fit the byte budget, and how numeric targets in `forget`/`history` relate to listing numbers. bsqlite measurements show brief query cost at 10k rows is about 20 ms when sorting in memory, so the contract must keep formatting/budget costs bounded.

## Decision

- Ordering: tiers are primary — (1) pinned, `created_at DESC`; (2) unpinned memories with a topic, sorted by signal = `recall_count + version-chain depth` DESC then `created_at DESC`; (3) topicless loose notes, `created_at DESC`. Within any tier, current repo scope precedes `global`; final deterministic tie-break is `id ASC`. This follows PRD §8's tier list; the illustrative §2 example is not normative.
- Bare `membox` and MCP `brief` use the same defaults (`max_bytes = 4096`, `max_items = 30`), content text, and ordering. `bytes` is the UTF-8 byte length of the returned content text and must satisfy `bytes <= max_bytes`.
- Budget algorithm: reserve room for the omission footer `(+N more, use recall)\n` using the worst-case omitted digit count; append full item lines while they fit `max_items` and remaining budget; when the next item does not fit, include it with its text line's note truncated at a UTF-8 character boundary plus `...` if at least a small prefix fits, then stop. Append the footer when anything is omitted; never split a multi-byte character and never exceed `max_bytes`. `structuredContent.items` carries the full notes of included items; `content` is the compact byte-budgeted text.
- `topics_in_use`: distinct topics among the included items, in first-appearance order, rendered within the same budget (truncated/dropped from the tail if needed) and present in `structuredContent`.
- Numbering and targets: list numbers are 1-based indexes into the current bare `membox` display list (same defaults and budget/omission rules). `forget <target>` and `history <target>` resolve numeric targets only against that list; `mb_` ids resolve directly; anything else is a topic resolved repo-active, then global-active, then (for `history`) latest chain for that topic in repo/global. Recall results do not advertise cross-command numeric targets; their output is topic/note/scope only. Update PRD §9.3 accordingly.
- Parameter validation: MCP `max_bytes` (512–8192), `max_items` (1–50), `recall.limit` (1–20), integer types, note length (1–2000 bytes), and allowed scopes are strict; invalid values return `isError: true` with `invalid parameter: <name>` (do not silently clamp).
- **Amended (2027-01-02, v0.2):** Base ADR-0004 tiers, `recall_count + version-chain depth` signal (Q12), byte/item budgets, and four-verb surface stay, but v0.2 candidate composition and target resolution expand: per-call `path` selects the project ([ADR-0009](0009-per-call-mcp-project-resolution.md)); `brief` merges marked `conflict` rows first in their base tier (topic-rule tier for topic conflicts, topicless tier for topicless lineage conflicts) with top-level `conflicts` count and per-item `status` ([ADR-0011](0011-event-logs-replay-and-conflict-preservation.md), Q15) and merges `[local]` items from the local channel ([ADR-0010](0010-physical-isolation-of-local-memories.md)); `forget`/`history` list numbers resolve against that merged resolved-project brief, while topic targets apply shared-before-local channel precedence and report `channel`. `usage.hit_count` never changes brief signal ([ADR-0012](0012-memory-metadata-and-local-usage.md)). See [v0.2 spec](../specs/v0.2.md) D3-D5.

## Consequences

- Holdout scenario 7 (pinned early rule plus 40 recent loose notes inside 4096 bytes) is guaranteed by tier ordering; scenario 10 (long Chinese notes with `max_bytes: 512`) returns a truncated UTF-8-safe item plus omission footer rather than an empty list.
- `brief` sorting loads active repo+global rows and chain pointers; at 10k rows this measured about 20 ms query time, leaving headroom under the 50 ms end-to-end target when combined with the read fast path in ADR-0002.
- Numbering is deterministic for a given database state and CLI invocation, with no persisted "last listing" state.
