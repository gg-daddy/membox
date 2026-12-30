# ADR-0003: Topic-drift similarity check

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §7.2, §14.2; ADR-0001

## Context

On a topicless remember or a new topic, membox searches the same scope's active memories for similar notes and reports up to 5 `similar_topics`. bsqlite rejects `OR`, so probing all terms costs one FTS query per term. On the 10k fixture, FTS-only per-term queries without the scope join cost about 3–4 ms each (6 terms = 18.3 ms), while scanning scoped active rows alone costs 8.2 ms; the PRD target is < 10 ms extra time.

## Decision

- Build the term set from the new note plus the new topic when present, using the same CJK bigram + whitespace Latin tokenization and deduplication as recall.
- Discover candidates progressively with FTS-only per-term queries on `memories_fts` (no `memories` join, no scope filter in SQL): probe at most 2 terms per remember. Priority: topic-derived terms first, then remaining terms by decreasing byte length (ties keep original order). Each probe returns top rowids by `bm25()` (hydrate by primary key afterward and filter `status = 'active'`, matching scope, and not the row being written).
- Hydrate at most the top K rowids per probe (K tuned during implementation to keep the extra time under 10 ms; start at 16), deduplicate by rowid keeping the lowest rank, and stop early when at least 5 scoped candidates are found.
- Compute similarity over the full distinct term set: ratio = terms present in candidate `topic + " " + note` (ASCII case-folded; CJK substring check) / total terms. Keep candidates with ratio >= 0.5; order topic-bearing first, then similarity descending, then rank/text for determinism, capped at 5.
- Hints never block or fail the remember; the write always completes and returns even if candidate discovery yields none. Constants (threshold, probe cap, K) are named constants so they can be tuned with benchmark evidence.

## Consequences

- Similarity discovery is a heuristic rather than an exact OR top-5; capping probes to 2 terms bounds worst-case latency under 10 ms on the 10k fixture, at the cost of occasionally missing candidates that share only late/low-priority terms. Holdout scenario 6 (deploy-branch vs deployment-branch) is covered by topic/note shared long terms.
- Tests must include the drift example, threshold boundaries, same-scope filtering, and a 10k benchmark asserting the extra remember time stays within target; if the cap proves too lossy, revisit with a derived term index rather than increasing probes.
