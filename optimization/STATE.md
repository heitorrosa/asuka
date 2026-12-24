# STATE - Harness RL Optimization Campaign

Updated: 2026-12-24
Phase: Act I in progress (iteration 1 evaluated and reverted; next prerequisite is Tier 0 config invariant)
Act: Act I (root-cause friction elimination)

## Active hypothesis
- H0 (confirmed): mandatory control files plus isolated sandbox, headless trace capture, deterministic teardown, and Baseline 0 are operational.
- H1-cycle (evaluated + reverted): default non-review task review_mode `subagent` -> `self` (commit d2436797917cef2b966144e38d4a660e7eee3fd6, base 231f66dffa975b9b761a270ad7deb6bb7160cebf). Gate verdict revert: Tier 0 failed `opencode-config` (pre-existing base 231f66d: top-level and asuka webfetch/websearch are allow, must be deny); Tier 1 not evaluated. Informational compare also failed `no_new_failure_signatures` (dev harness_teardown_error 9->10, rejected_tool:execute 51->65, source_read:agents 6->7; held-out rejected_tool:execute 45->46, retry_spiral:shell 0->1), so H1 is not promotable even apart from the config failure. Ledger seq 2 sha256 f4427e262d8af202c6c8204b9e12a9565d2eb2c6c103b62fd442d50cbce1846c. Details: optimization/experiments/act1-h1.md.
- Next active (H1 next): fix INV-01/ACT1-11 by making top-level and asuka webfetch/websearch deny in opencode.json (Tier 0 opencode-config), then re-evaluate a clean review-lifecycle candidate only if it passes no_new_failure_signatures.
- H2 (queued): read-shell schema and rejection feedback drive retries and plugins/ spelunking.
- Retained original queue H1 agent prompt drift and H2 read-shell schema/feedback for following iterations.

## MISSION coverage
- Total IDs: 104
- Checked: 4 / 104 (CTRL-01, CTRL-02, CTRL-03, CTRL-08)
- Remaining: 100 / 104 (ACT1-16 remains unchecked; H1 gate failed)

## Metrics
- Baseline 0: 3/105 overall (2.857%); dev 1/60 (1.667%), held-out 2/45 (4.444%); 21 tasks x 5 trials, Tiers 1-4; 105 raw traces at /home/h/.local/share/opencode/harness-runs/baseline0/traces.jsonl.
- Baseline 0 tokens/latency: dev effective tokens median 133095.5 / p90 274593, cache hit 0.8251, round trips median 34.5, wall median 123842 ms / p90 231298 ms; held-out effective median 153300 / p90 334745, cache hit 0.8232, round trips 39.1.
- Baseline 0 failures: board_gate_error 446 dev / 266 held-out; invalid_recipient 73 / 61; source_read:plugins 142 / 103; rejected_tool:execute 51 / 45; retry_spiral:execute 6 / 6; read_shell_rejection:disallowed_verb 1 / 6; question_call 4 held-out; harness_teardown_error 9 / 5. Plugin reads 153 dev / 112 held-out.
- Candidate H1 (d243679, reverted): dev 7/60 (0.1167), held-out 4/45 (0.0889); gate revert (Tier 0 opencode-config, 8/9); compare failed new-failure-signature regression (dev harness_teardown_error 9->10, rejected_tool:execute 51->65, source_read:agents 6->7; held-out rejected_tool:execute 45->46, retry_spiral:shell 0->1). Informational: dev effective tokens median 113837.0 / p90 263899, cache hit 0.82959, round trips 34.28, gate friction 519->147, plugin_reads 153->90, source_read:plugins 142->80; held-out effective median 158017 / p90 308382, cache hit 0.81378, round trips 37.62, gate friction 327->147, plugin_reads 112->65, source_read:plugins 103->60. Artifacts: /home/h/.local/share/opencode/harness-runs/act1-h1-gate.json, act1-h1-compare.json, act1-h1-merged/traces.jsonl.
- Best dev: Baseline 0 only (1/60 passed; no promoted candidate yet).
- Best held-out: Baseline 0 only (2/45 passed; no promoted candidate yet).
- Ledger: optimization/ledger.jsonl (2 entries: seq 1 baseline iteration 0 + seq 2 revert; ledger-verify ok, 0 errors).
- Integrated baseline commit: c21b194 (merge of 6eddf31).

## Phase 0 planner synthesis (decisions)
- Harness: permanent Python 3 stdlib under optimization/; no new deps; docs/development.md scripts convention; SQLite transcript capture.
- Model: opencode-go/deepseek-v4.1-flash (display DeepSeek V4.1 Flash 1214; variants low/high/max); binary /home/h/.opencode/bin/opencode v2.6.7.
- Headless probe: opencode run --standalone --format json --model opencode-go/deepseek-v4.1-flash.
- Isolation env: HOME, XDG, OPENCODE_CONFIG_DIR, OPENCODE_CONFIG, OPENCODE_DB, OPENCODE_BOARD_DIR, BOARD_ADMISSION_LOG, BOARD_HOOK_TRACE_LOG, MEMO_ENDPOINT, MEMO_TOKEN.
- Tokens: exact source is SQLite session/part tables (board metrics undercount cache).
- Board state: <root>.json, <root>.tasks.json, <root>.metrics/, briefs/logs; config.board_dir is ignored, use OPENCODE_BOARD_DIR.
- Memo drift: default endpoint localhost:8000/mcp, docs say 5000 (known drift).
- Frozen suite: >=5 trials/task, dev + held-out, Tier 1-5 IDs, programmatic verifiers.

## Start-level plan
1. Act I: attack H1 agent prompt drift and H2 read-shell schema/feedback with one trace-anchored hypothesis at a time through isolated multi-trial gates.
2. Act I remainder: fix remaining board/memo/skills/cache faults; then Act II capability expansion under the same gates.
3. Keep the scheduled automation running with single-flight lock until all 104 MISSION IDs are verified green.

## Known next actions
- Fix opencode.json webfetch/websearch deny (INV-01/ACT1-11) and validate Tier 0 opencode-config.
- Preserve no_new_failure_signatures requirement; re-evaluate a clean review-lifecycle candidate only after that passes.
- Continue one hypothesis per cycle; run a Baseline 0 trace autopsy on highest-friction signatures and harvest minimal dev regressions.
- Load the self-optimization skill; execute one attributable hypothesis per cycle through Tier 0 and Tier 1 gates.
- Update STATE.md and the append-only ledger after every iteration.
