---
name: self-optimization
description: Use when tuning a harness with isolated eval cycles
---

# Self-Optimization

A reusable procedure for running a trace-driven self-optimization campaign on an agent harness. It works for any model or workflow: adapt the control files, benchmark registry, and verifier commands to the target harness while keeping the isolation, measurement, gating, and persistence rules. Run commands with `python3` on POSIX and `python` on Windows.

## When to Use

- A harness has an immutable mission/state file and a benchmark or eval loop, and changes should be repeatable instead of ad hoc.
- You need to turn real failure traces into benchmark tasks and test one falsifiable hypothesis at a time.
- You are handed a model or workflow change and must prove it with multi-trial dev and held-out gates before promotion.
- You need to run or resume a scheduled optimization cycle safely under a single-flight lock with an append-only ledger.

## Procedure Steps

1. **Read control files fresh.** Read the immutable mission checklist, living state tracker, coverage audit, and latest ledger entries at the start of every cycle and after any context compaction. Never weaken or delete mission items; tick a box only with concrete evidence.
2. **Acquire the single-flight lock.** Check the cycle lock (`cycle-check-lock` and `cycle-status` in `optimization/cli.py`, or the target harness equivalent). If another run is active, exit as a no-op without editing state.
3. **Diagnose one bottleneck.** Inspect the highest-friction or failing traces directly. Pick one failure mode or capability gap and write one falsifiable hypothesis anchored in trace evidence. Do not bundle speculative rewrites.
4. **Isolate the experiment.** Create a dedicated git worktree or sandbox copy per candidate. Isolate config, board state, hook logs, memo test endpoint/state, and temp workspaces (`OPENCODE_CONFIG_DIR`, `OPENCODE_BOARD_DIR`, `BOARD_ADMISSION_LOG`, `BOARD_HOOK_TRACE_LOG` on this harness; the target's equivalents elsewhere). Use deterministic workspace resets, per-task timeouts, and process-group plus port teardown (for example port 8080) so no server lingers. Never destabilize the live config.
5. **Measure with repetitions.** Run at least 5 independent trials per task on the development split, then the frozen held-out split. Record exact input/output/reasoning/cached tokens, effective burn, prompt-cache hit ratio, static overhead, round trips, wall latency (median/p90/max), failure signatures, gate stalls/flags, question false positives/negatives, memo faults, swarm metrics, and programmatic verifier outcomes (files, diffs, live HTTP 200, tests, integrated commits, persisted state).
6. **Gate in order.** Enforce Tier 0 first: all target test suites (for this harness, `node --test test/*.test.js` under `plugins/board`, 239+ tests), the documentation check (`python3 scripts/check-doc-changes.py`, or `python` on Windows), immutable invariants, zero pass-rate regression, and zero new failure signatures. Then enforce Tier 1: repeatable gains across median/p90 tokens, cache hit ratio, round trips, latency, failure counters, or capability pass rate without unverified bloat. Gate on both dev and held-out.
7. **Keep or revert.** Commit a verified repeatable win only. On regression, a non-repeatable gain, or held-out overfit, `git revert` the candidate diff. Preserve the hypothesis, diff, trial delta, and verdict in the append-only ledger.
8. **Persist and report.** Update the living state tracker, append the ledger entry, and verify the ledger (`ledger-verify`). Emit a quiet outcome-only report only for a verified promotion, phase transition, or unrecoverable blocker. On later intervals, re-check control files and shift to low-frequency regression-watch and trace harvesting once the campaign converges.

## Pitfalls

- Editing the live config or shared state during a trial, or reusing one worktree across candidates.
- Accepting a lucky single-trial gain or tuning against the held-out split.
- Bundling multiple hypotheses into one change, or adding benchmark-specific hints to prompts.
- Weakening an immutable boundary (permissions, read-shell restrictions, board gates, review/verdict authorization, memo single-writer, question tool) to move a metric.
- Rewarding telemetry instead of ground truth, or quoting verifier output instead of running it.
- Leaving servers, child processes, or port 8080 bound after a run.
- Acting from stale summaries without re-reading mission/state/ledger after compaction.
- Breaking Windows portability (`python` vs `python3`, `os.homedir()`/`os.tmpdir()` paths, POSIX-only shell syntax in cross-platform scripts).
- Storing secrets or credentials in a memory, repo, ledger, or report.
- Treating "no witness found" as a stop; end with a verified promotion/revert, an exact determination, or a precise frontier with measured numbers and the reason it cannot continue.

## Verification

- Confirm the lock was checked and released, and no concurrent cycle touched state: `cycle-status` and `cycle-check-lock` report the expected idle state.
- Confirm Tier 0: `cd plugins/board && node --test test/*.test.js` passes (239+ tests), `python3 scripts/check-doc-changes.py` is green (`python` on Windows), and every immutable invariant is unchanged.
- Confirm Tier 1: `compare` and `gate` show repeatable multi-trial gains on median/p90 tokens, cache hit ratio, round trips, latency, failure counters, or capability pass rate on dev and held-out.
- Confirm the ledger: `ledger-verify` passes and the latest entry contains hypothesis, diff, trial delta, and verdict.
- Confirm state: `STATE.md` reflects phase/act, checked IDs, Baseline 0 vs best dev/held-out numbers, and active hypothesis; `MISSION.md` changes are evidence-backed boxes only.
- Confirm isolation and teardown: candidate worktrees/sandboxes were removed or retained per policy, no server process remains, port 8080 is free, and `git diff --check` is clean.
- Confirm the report is outcome-only and claims match the recorded commands and counts.
