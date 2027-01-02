# ADR-0001: FTS5 search strategy with bsqlite v0.0.27

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §6.3, README "Verified on Blood 0.0.27"

## Context

bsqlite v0.0.27 supports FTS5 virtual tables, `unicode61`/`porter`, and `bm25()`, but its MATCH parser accepts only quoted/bare space- or `AND`-separated terms with optional trailing `*`; `OR`, `NOT`, `NEAR`, grouping characters, and column filters fail with `Unsupported`/`Sql`. `trigram` is unsupported and `unicode61` treats a contiguous CJK run as one token.

## Decision

- Maintain `memories_fts(topic, note, cjk)` manually in the same `transaction_immediate` as memory writes; insert only `active` rows, delete by `memories.rowid` when a row changes to `superseded`/`forgotten`. `cjk` stores space-joined adjacent CJK bigrams for topic and note (single-character CJK runs contribute the single character).
- Build query terms from the query: CJK runs become bigram terms, other text splits on whitespace, and the last Latin term gets a trailing `*` after its closing quote; every term is wrapped in quotes with internal `"` doubled.
- Do not emit a single OR MATCH expression. For `recall`, run one parameterized FTS query per term, merge rows by `rowid` keeping the lowest `bm25()` rank, hydrate filtered `active` rows in the current repo + `global` (or the requested scope), and order by `rank ASC, created_at DESC, id ASC`.
- If the query contains single-character CJK terms, also run a parameterized `LIKE '%' || ? || '%'` candidate query over `topic`/`note` filtered by status and scope; FTS-only ranking cannot match a middle character inside a two-character bigram token. Do not change `cjk` to unigrams, so overlapping bigrams remain reconstructible as first bigram + suffix after the first character of each following bigram.
- The `OR`-joined SQL in the PRD remains useful only for external `sqlite3` inspection; membox code must not send `OR`/`NOT`/`NEAR`/column filters to bsqlite.
- For exact CJK containment queries where intersection is desirable (e.g. all bigrams of one phrase), `AND` of quoted terms is supported and may be used where the contract calls for intersection (similarity discovery is handled in ADR-0003).
- **Amended (2027-01-02, v0.2):** `memories_fts` still contains only `active` rows. Per [ADR-0011](0011-event-logs-replay-and-conflict-preservation.md) and [v0.2 spec D4](../specs/v0.2.md) (Q15), `recall` additionally runs separate indexed `status = 'conflict'` queries and merges matching `conflict` rows marked (`[conflict]` / `status: "conflict"`) so both concurrent sides are visible. `superseded` and `forgotten` remain excluded from recall, and no `OR` MATCH expression is introduced.

## Consequences

- Multi-term recall costs one FTS query per term; measured 10k-row p95: 16 ms (1 term), 33 ms (2 terms), 20 ms (3 CJK bigrams), within the 50 ms target.
- Ranking across terms is defined by the best per-term bm25 rank, merged deterministically, not by a single SQLite OR expression; tests must assert this ordering.
- Hostile inputs are contained by quoting each term and validating/branching on empty term lists; punctuation-only quoted terms yield zero rows rather than syntax errors.
