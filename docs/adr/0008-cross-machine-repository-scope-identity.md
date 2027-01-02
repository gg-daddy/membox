# ADR-0008: Cross-machine repository Scope identity

- Status: Accepted
- Date: 2027-01-02
- Related: [v0.2 spec](../specs/v0.2.md); PRD §5.2; ADR-0002; GLOSSARY "Scope"

## Context

In v0.1 a repository Scope hashes the canonical primary checkout path, so one repository has different `repo:<id>` values on M4, M1, `omarchy-dev`, and different clone directories. Cross-machine memory requires one identity for the same repository without merging forks or unrelated local directories by accident. Git metadata must be read without C FFI; remote path case is not uniform across hosting providers.

## Decision

- Resolve `repo:<id>` identity input in strict first-match order:
  1. `.membox-id` at the primary checkout root (for a linked worktree, accept the worktree-root file only when the primary root has none). Content is one trimmed line matching `[a-z0-9][a-z0-9._-]{0,63}`; identity input is `id:<value>`. Invalid content emits a warning (surfaced by `doctor` and in non-stdout warnings/metadata) and falls back to the Git remote step, never failing the command solely for that reason.
  2. Normalized network remote URL read in pure Blood from common-dir `config`. Remote precedence is `origin`, else the only remote, else the lexicographically smallest remote name. `doctor` warns when there is no `origin` and more than one remote. Identity input is `url:<host/path>`.
  3. Smallest root commit SHA (full lowercase hex, commits with no parents reachable from HEAD) when no usable network remote exists: `root:<sha>`. Empty repositories and shallow repositories whose root is not locally present skip to step 4; `doctor` reports shallow/root fallback.
  4. Local-only path identity input `path:<machine-id>:<canonical primary root>` (or canonical cwd outside Git). It is salted with `machine-id`, is never a cross-machine identity, and its memories are stored in the local channel.
- Remote normalization produces `host/path`: accept `git@host:owner/repo.git`, `host:owner/repo`, and `ssh`, `https`, `http`, `git`, or `git+ssh` URLs; drop scheme, userinfo, port, trailing `/` characters, and one trailing `.git` (then trailing `/` again). Lowercase `host` always. Lowercase the path only for `github.com`, `gitlab.com`, and `bitbucket.org`; preserve path case for every other host. Ignore `file://` and absolute or relative filesystem-path remotes as cross-machine identities (skip to root commit after selection).
- Compute `id` as the first 16 lowercase hex characters of `Xxh64` over the complete prefixed identity input. Keep `scope_label` rules from v0.1 (`origin` repository name, else primary root or cwd basename, with existing disambiguation).
- Continue resolving `.git` files, `gitdir:`, `commondir`, `--separate-git-dir`, submodules, bare repositories, and linked worktrees from the common dir / primary root so worktrees share identity.
- Prefer pure file reads for root commits (loose objects with `std.compress` and pack indexes where practical). When packed-object reading is impractical, FFI-free `std.sys.Process` may run `git rev-list --max-parents=0 HEAD` directly (no shell), with a 2000 ms timeout, noninteractive Git environment, and no network access. If `std.sys.Process` cannot be used without `.Ffi`, do not use it; fall back to local-only path identity.
- Safe v0.1 to v0.2 migration is mandatory even though zero v0.1 `membox` databases exist on M4, M1, or `omarchy-dev` as of 2027-01-02. Before changing `schema_version = '1'`, create a WAL-consistent backup via the spec's `backup_database` protocol (`backups/membox.db.pre-v0.2.<timestamp>`): serialize source writers briefly to copy main DB plus current WAL into a fresh temp backup (excluding `-shm`), checkpoint the copied WAL offline on the temp copy, verify `PRAGMA integrity_check`, zero-row `PRAGMA foreign_key_check`, and exact byte equality of canonical snapshots covering every table, every column, rowids, all FTS virtual/shadow rows, and all `sqlite_master` schema objects, remove temp sidecars, and atomically publish with no overwrite. Raw `.db`-only copies and direct writes to the final backup path are forbidden. Synthesize deterministic `remember`/`pin`/`forget` events that preserve row IDs, chronology, status, `supersedes` links, pin state, and counters. Map a legacy repository scope only when its v0.1 path hash matches a verified canonical root on this machine (initially the current resolved project root); keep `global` global. Store unmapped machine-local legacy scopes in the local channel rather than shared syncable logs. Record mappings in `scope_aliases(old_scope, new_scope, legacy_label)` (`new_scope = old_scope` for retained legacy scopes), update reads to follow aliases, and set `schema_version = '2'` only when migration commits. Migration is idempotent and `doctor` lists legacy scopes.

## Consequences

- The same repository matches across machines through `.membox-id`, a network remote, or shared root history; forks differ unless `.membox-id` deliberately unifies them.
- Path-only identities never collide with another machine's path identities, and their memories cannot enter shared `events/` logs.
- Changing a remote URL changes identity unless `.membox-id` is committed. Invalid `.membox-id` files are visible operational warnings, not silent identity changes or hard failures.
- `doctor` exposes the winning source (`membox-id`, `remote`, `root`, or `local-path`) and every identity warning. ADR-0002's no-external-`git` rule is amended only for the bounded root-commit fallback above; its no-C-FFI rule is unchanged.
