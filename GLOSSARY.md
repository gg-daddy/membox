# membox Glossary

Single bounded context. Use these terms in code, issues, tests, and docs.

- **Memory**: one row in `memories`, identified internally by `id` (or a displayed list number in human output). A memory is a `note` plus optional `topic`, plus lifecycle metadata.
- **Note**: the clear sentence stored in a memory; UTF-8, 1–2000 bytes.
- **Topic**: optional normalized anchor (`lowercase`, trimmed, 1–64 bytes, letters/digits/`-_.`/`/`/CJK; not purely numeric) that makes memories of the same subject supersede each other.
- **Topicless memory**: a memory with `topic IS NULL`. Remember dedupes identical active notes within a scope and never supersedes between different notes.
- **Scope**: internal ownership key: `global` or `repo:<id>`. The id is the first 16 hex chars of a stable hash (Xxh64) of the canonical repository root path (or canonical cwd fallback), shared by all worktrees of the repository.
- **Scope label**: human-readable name for a **Scope**: `global`, or the repository name derived from the `origin` remote URL (falling back to the checkout directory name), prefixed with `<parent>/` when the name is `global` or collides with another repository.
- **Pinned**: `pinned = 1`; a memory that sorts first in the brief and survives recent loose notes.
- **Recall count**: `recall_count`; incremented when the memory is returned by `recall` and when a new version evolves from it.
- **Version chain**: rows sharing `(scope, topic)` linked by `supersedes_id` from newer to older. Newer rows point to the preceding row for that topic; chains are linear and acyclic.
- **Status**: `active` (live), `superseded` (replaced by a newer same-topic memory), `forgotten` (soft-deleted). `superseded` and `forgotten` are terminal.
- **Evolution**: remembering a different note for a topic with an active memory: old row becomes `superseded`, new row becomes `active` with `supersedes_id` pointing to the old row and inheriting its pinned flag unless specified.
- **Pin update**: remembering the same note with a different pin on an active memory updates `pinned` in place without creating a new version.
- **Idempotent retry**: remembering the same note and effective pin for an active memory returns the existing memory with `unchanged: true` and creates no row.
- **Brief**: the prioritized, byte-bounded view of active memories in the current repository scope plus `global`; tiers are pinned, topic rules by signal score (`recall_count + version-chain depth`), then topicless loose notes. Bare `membox` and the MCP `brief` tool show the same content with defaults `max_bytes = 4096`, `max_items = 30`.
- **Topics in use**: distinct topics among the items included in a brief, in first-appearance order, shown within the same byte budget.
- **Omission footer**: `(+N more, use recall)`, appended inside the brief's byte budget when items were omitted.
- **List number**: 1-based index in the current bare `membox` brief display order; accepted by `forget` and `history` as a numeric target.
- **Target**: a value accepted by `forget`/`history` (MCP `forget` too): list number, internal id (`mb_` + 16 lowercase hex), or topic.
- **Target resolution**: numeric -> current bare `membox` display list; `mb_...` -> existing id; otherwise topic -> active memory in current repo scope, then active in `global`; `history` may also resolve the latest chain for a topic with no active memory. Missing target exits 3.
- **Similarity hint**: on remembering a new topic or a topicless memory, a non-blocking list of up to 5 active memories in the same scope whose topic/note overlaps the new memory's terms (ratio >= 0.5); topic-bearing candidates sort first, then by similarity. Returned as `similar_topics`.
- **CJK bigrams**: deterministic adjacent two-character tokens generated for contiguous runs of Han/Hiragana/Katakana/Hangul; stored in the FTS `cjk` column. A one-character run contributes that single character.
- **Term**: one quoted FTS search token derived from the query (CJK bigram or whitespace-split Latin word); the last Latin term carries a trailing `*` prefix operator.
- **FTS index**: the `memories_fts` FTS5 table (`topic`, `note`, `cjk`, `unicode61`) maintained by the application in the same transaction as memories; only `active` memories are present, keyed by `memories.rowid`.
- **Read**: any observation of active memories (brief, recall, read-only checks); must never expose `superseded` or `forgotten` rows.
- **Connect**: the `membox connect` setup command that detects local coding agents, backs up configs, registers `membox mcp` with the right `MEMBOX_AGENT`, and optionally adds the brief instruction line.
- **Agent config**: one of OpenCode `opencode.json`, Pi `mcp.json`, Claude Code `~/.claude.json`, Codex `config.toml`, Cursor `mcp.json`.
- **Instruction line**: `At session start, call the membox "brief" tool and follow what it says.`
