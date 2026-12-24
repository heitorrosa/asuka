# Act I Iteration 1 - H1 review_mode default

Date: 2026-12-24
Status: evaluated and reverted (gate verdict revert; ledger seq 2)
Hypothesis: defaulting non-review task review_mode from `subagent` to `self` reduces reviewer-lifecycle refusals/timeouts and increases pass rate without weakening explicit subagent review.

## Candidate
- Commit: d2436797917cef2b966144e38d4a660e7eee3fd6
- Parent/base: 231f66dffa975b9b761a270ad7deb6bb7160cebf
- Change: default non-review task review_mode changed from `subagent` to `self`.
- Target files (reverted): plugins/board/src/gates/review-policy.js, plugins/board/src/tools/board.js, plugins/board/test/review-policy.test.js, plugins/board/test/review-transitions.test.js, plugins/board/test/review-wake.test.js.
- Candidate tests: 307 run, 302 pass, 0 fail, 5 skipped.
- Worktree removed via board_worktree_remove for t-my1cpd6f-7a99.

## Evaluation
- Batch: 105 traces = 21 tasks x 5 trials (dev 60, held-out 45), Tiers 1-4.
- During batch execution the config timeout killed the first run at 97/105; remaining T4-H-02 / T4-H-03 trials ran as act1-h1b and were merged into act1-h1-merged/traces.jsonl (105 lines). Gate evaluated act1-h1-merged.
- Evaluation task t-my1d5d48-748d was cancelled after completion because liveness marked it stalled despite successful measurement; results, gate and ledger are durable.
- Artifacts:
  - /home/h/.local/share/opencode/harness-runs/act1-h1/traces.jsonl (first 97 traces)
  - /home/h/.local/share/opencode/harness-runs/act1-h1b/traces.jsonl (remaining 10 traces)
  - /home/h/.local/share/opencode/harness-runs/act1-h1-merged/traces.jsonl (105 lines, gate input)
  - /home/h/.local/share/opencode/harness-runs/act1-h1-gate.json
  - /home/h/.local/share/opencode/harness-runs/act1-h1-compare.json
  - /home/h/.local/share/opencode/harness-runs/act1-h1b/summary.json

## Gate Tier 0 (8/9 pass, verdict revert)
- Failed: opencode-config - top-level permissions grant webfetch/websearch and asuka webfetch/websearch are allow; must be deny. Pre-existing in base 231f66d, not caused by candidate.
- Passed: read-shell, agents, board-tests (302/307 pass, 0 fail, 5 skipped), optimization-tests (174 ran), doc-changes, freeze-integrity, secrets-diff, benchmark-hints.
- Tier 1 not evaluated by gate beyond compare evidence.
- Ledger: seq 2 appended, sha256 f4427e262d8af202c6c8204b9e12a9565d2eb2c6c103b62fd442d50cbce1846c; reason "revert: Tier 0 failed: opencode-config".
- ledger-verify: passed with 2 entries, 0 errors.

## Informational compare (not promotable)
- Pass rate: dev 1/60 -> 7/60 (0.0167 -> 0.1167); held-out 2/45 -> 4/45 (0.0444 -> 0.0889).
- Tokens/latency: dev effective tokens median 133095.5 -> 113837.0, p90 274593 -> 263899, cache hit 0.82509 -> 0.82959, round trips 34.5 -> 34.28; held-out effective median 153300 -> 158017, p90 334745 -> 308382, cache hit 0.82318 -> 0.81378, round trips 39.09 -> 37.62.
- Friction: dev board_gate_friction 519 -> 147, plugin_reads 153 -> 90, source_read:plugins 142 -> 80; held-out gate friction 327 -> 147, plugin_reads 112 -> 65, source_read:plugins 103 -> 60.
- Compare failed `no_new_failure_signatures`: dev harness_teardown_error 9 -> 10, rejected_tool:execute 51 -> 65, source_read:agents 6 -> 7; held-out rejected_tool:execute 45 -> 46, retry_spiral:shell 0 -> 1. Compare reason: "revert: failed checks: no_new_failure_signatures (primary metric evidence: pass_rate)".
- Conclusion: H1 is NOT promotable even apart from the pre-existing config failure.

## Next action
Fix INV-01 / ACT1-11 by making top-level and asuka webfetch/websearch deny in opencode.json, then validate Tier 0 opencode-config green (and keep no_new_failure_signatures required). Only then re-evaluate a clean review-lifecycle candidate; preserve the compare requirement that no failure signature increases. ACT1-16 stays unchecked.

## Notes
- Generated untracked optimization/lib/__pycache__ from campaign Python runs removed.
- Original queue retained for following iterations: H1 agent prompt drift and H2 read-shell schema/feedback.
