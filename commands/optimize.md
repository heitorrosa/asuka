---
description: Run one safe self-optimization cycle for the Asuka harness: read control files, acquire the single-flight lock, test one trace-driven hypothesis in an isolated multi-trial eval, gate it, commit or revert, persist evidence, and report only verified outcomes.
---

# Optimize

Run one safe optimization cycle against the harness. One cycle is one trace -> hypothesis -> isolated multi-trial eval -> gate -> commit/revert block. Never run two cycles concurrently.

## Inputs

Read these fresh before acting:

- `optimization/MISSION.md` (immutable checklist; only tick `[ ]` to `[x]` with evidence)
- `optimization/STATE.md` (living tracker)
- the latest entries in `optimization/ledger.jsonl`

## Steps

1. **Acquire the lock.** Use the `cycle-check-lock` and `cycle-status` subcommands of `python3 optimization/cli.py` (`python optimization/cli.py` on Windows) to check the single-flight lock. If another cycle holds it, exit as a no-op and do not modify files; otherwise hold the lock for this cycle.
2. **Run one stateful cycle.** Follow `skills/self-optimization/SKILL.md` and `optimization/lib/cycle.py`. Pick the single highest-leverage bottleneck from real traces, state one falsifiable hypothesis, and evaluate only that change. Keep all candidate work in the dedicated git worktree/sandbox with isolated `OPENCODE_CONFIG_DIR`, `OPENCODE_BOARD_DIR`, `BOARD_ADMISSION_LOG`, `BOARD_HOOK_TRACE_LOG`, and memo test endpoint/state. Never touch the live config.
3. **Measure.** Run baseline and candidate with at least 5 independent trials per task on the frozen dev split, then the held-out split. Use `baseline`, `trial`, and `compare` and record exact tokens, cache hit ratio, static overhead, round trips, median/p90/max latency, failure signatures, board stalls/flags, question false positives/negatives, memo faults, swarm metrics, and programmatic verifier results.
4. **Gate.** Run `gate`. Tier 0 must stay green: the full board suite (`cd plugins/board && node --test test/*.test.js`, 239+ tests), `scripts/check-doc-changes.py`, every immutable invariant, zero pass-rate regression, and zero new failure signatures. Tier 1 needs repeatable gains across median/p90 tokens, cache hit ratio, round trips, latency, failure counters, or capability pass rate without unverified bloat, on both dev and held-out.
5. **Commit or revert.** Commit only a verified, repeatable win that passes dev and held-out gating and preserves the immutable boundaries. Otherwise `git revert` the candidate. Never promote on a single trial or a held-out loss.
6. **Persist evidence.** Append hypothesis, diff, trial delta, and verdict to `optimization/ledger.jsonl`; update `optimization/STATE.md` with phase/act, checked vs remaining IDs, Baseline 0 vs best dev/held-out numbers, and active hypothesis; verify the ledger with `ledger-verify`; release the lock.
7. **Report quietly.** Emit an outcome-only summary only for a verified promotion, phase transition, or unrecoverable blocker. Include the exact verification commands and pass/fail counts. No progress stream and no raw logs.
