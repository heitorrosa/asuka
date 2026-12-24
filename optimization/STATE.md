# STATE - Harness RL Optimization Campaign

Updated: 2026-12-24
Phase: Phase 1 complete: isolated harness, frozen Tiers 1-5 suites, and Baseline 0 recorded; Act I ready (MISSION/STATE sync: CTRL-08 marked in MISSION.md)
Act: Act I (root-cause friction elimination) - pending first iteration

## Active hypothesis
- H0 (confirmed): mandatory control files plus isolated sandbox, headless trace capture, deterministic teardown, and Baseline 0 are operational.
- H1 (next): drifted/bloated agent prompts weaken flash-model adherence.
- H2 (next): read-shell schema and rejection feedback drive retries and plugins/ spelunking.

## MISSION coverage
- Total IDs: 104
- Checked: 4 / 104 (CTRL-01, CTRL-02, CTRL-03, CTRL-08)
- Remaining: 100 / 104

## Metrics
- Baseline 0: 3/105 overall (2.857%); dev 1/60 (1.667%), held-out 2/45 (4.444%); 21 tasks x 5 trials, Tiers 1-4; 105 raw traces at /home/h/.local/share/opencode/harness-runs/baseline0/traces.jsonl.
- Baseline 0 tokens/latency: dev effective tokens median 133095.5 / p90 274593, cache hit 0.8251, round trips median 34.5, wall median 123842 ms / p90 231298 ms; held-out effective median 153300 / p90 334745, cache hit 0.8232, round trips 39.1.
- Baseline 0 failures: board_gate_error 446 dev / 266 held-out; invalid_recipient 73 / 61; source_read:plugins 142 / 103; rejected_tool:execute 51 / 45; retry_spiral:execute 6 / 6; read_shell_rejection:disallowed_verb 1 / 6; question_call 4 held-out; harness_teardown_error 9 / 5. Plugin reads 153 dev / 112 held-out.
- Best dev: Baseline 0 only (1/60 passed; no promoted candidate yet).
- Best held-out: Baseline 0 only (2/45 passed; no promoted candidate yet).
- Ledger: optimization/ledger.jsonl (1 baseline entry, ledger-verify ok).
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
- Run a Baseline 0 trace autopsy on the highest-friction signatures and harvest minimal dev regressions.
- Load the self-optimization skill; execute one attributable hypothesis per cycle through Tier 0 and Tier 1 gates.
- Update STATE.md and the append-only ledger after every iteration.
