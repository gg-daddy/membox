# ADR-0006: Pure model and `verify.Model` budget

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §11, §14.3; README "`verify.Model` spike"

## Context

The revised PRD defines three safety invariants on a bounded state machine (2 scopes, 2 topics + null topic, max 4 memories): unique active per `(scope, topic)`, acyclic/earlier-only version chains, and terminal rows invisible to reads. The v0.0.27 spike proved the full model with 4,258,449 states / 89M edges at depth 9, requiring `max_states` near 20,000,000 (release run about 31–37s, dev 86–115s, peak RSS ~1.86 GB); the default 200k cap returns `Bounded`. The real API returns `Explored.verdict`, requires an `ExploreOptions` argument, and `Proof.Proved` carries `ProofStats` enum payload. Symmetry folding is not useful above 32,768 concrete states; `deadlock: true` is vacuous when `Read` is always legal.

## Decision

- Put pure transitions (remember/supersede/pin/forget/read projection and invariant checks) in `src/model.blood` with no IO and no `verify` import; store uses the same functions. `impl verify.Model` and mutation tests live in `tests/model_tests.blood` (test-only `verify` dependency).
- **Amended (2026-12-31, Spec #8):** `src/model.blood` owns pure `Status` and the generic `remember` / `forget` transition planners (`plan_remember`, `plan_forget`, `ActiveCandidate`, `RememberPlan`, `ForgetPlan`) shared directly by `src/store.blood` and `tests/model_tests.blood`, while the bounded 4-slot `State` / `Membox` exploration harness, read projections, invariant audits, and defect-injection mutants live entirely in `tests/model_tests.blood`.
- Model the revised semantics: topicless remember dedupes same-note active rows and never supersedes; same-note different-pin updates pin in place; different-note same-topic supersedes and inherits pin; forget is idempotent on forgotten rows; terminal statuses never return to active. `RememberRetry` is an alias action of `Remember`.
- Check the three invariants in `check` on every reachable state (recompute read projections inside the check, not only after `Read`), and run `try_explore(ExploreOptions { name: "membox-model", max_states: .Some(20_000_000), max_depth: .Some(40), deadlock: true })` asserting `.verdict is .Proved { .. }`; give the test an explicit timeout (`blood test --timeout` or attribute) and document running it in release mode for faster CI while keeping a smaller-cap smoke model in the default loop.
- Keep mutation tests for all three invariants (each expected `.Violated`) plus a vacuity control showing a mutant survives when its invariant check is removed; this protects against a vacuous proof.
- Concurrency/idempotency guarantees (no lost writes, repeated remember idempotency, rollback leaves no partial write) are verified by multi-process integration tests and `std.Tape`/property tests, not claimed from the single-machine model.

## Consequences

- The full proof is heavy (seconds to minutes, GB-scale memory) and should be a dedicated gate/target rather than part of every fast edit loop; the core model unit tests and smaller bounds stay quick.
- `model.blood` must avoid `str` in state/action (use small integer/enum labels) and avoid symmetry folding until/unless concrete-state limits change.
