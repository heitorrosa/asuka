# STATE - Harness RL Optimization Campaign

Updated: 2026-12-23
Phase: Phase 0 planner swarm complete; implementation/canary next
Act: pre-Act I

## Active hypothesis
- H0 (unchanged): mandatory control files plus isolated sandbox, headless trace capture, deterministic teardown, and Baseline 0 are prerequisites.
- H1: drifted/bloated agent prompts weaken flash-model adherence.
- H2: read-shell schema and rejection feedback drive retries and plugins/ spelunking.

## MISSION coverage
- Total IDs: 104
- Checked: 3 / 104 (CTRL-01, CTRL-02, CTRL-03)
- Remaining: 101 / 104

## Metrics
- Baseline 0: not yet measured
- Best dev: none
- Best held-out: none
- Ledger: not yet created

## Phase 0 planner synthesis (decisions)
- Harness: permanent Python 3 stdlib under optimization/; no new deps; docs/development.md scripts convention; SQLite transcript capture.
- Model: opencode-go/deepseek-v4.1-flash (display DeepSeek V4.1 Flash 1214; variants low/high/max); binary /home/h/.opencode/bin/opencode v2.6.7.
- Headless probe: `opencode run --standalone --format json --model opencode-go/deepseek-v4.1-flash`.
- Isolation env: HOME, XDG, OPENCODE_CONFIG_DIR, OPENCODE_CONFIG, OPENCODE_DB, OPENCODE_BOARD_DIR, BOARD_ADMISSION_LOG, BOARD_HOOK_TRACE_LOG, MEMO_ENDPOINT, MEMO_TOKEN.
- Tokens: exact source is SQLite session/part tables (board metrics undercount cache).
- Board state: <root>.json, <root>.tasks.json, <root>.metrics/, briefs/logs; config.board_dir is ignored, use OPENCODE_BOARD_DIR.
- Memo drift: default endpoint localhost:8000/mcp, docs say 5000 (known drift).
- Frozen suite: >=5 trials/task, dev + held-out, Tier 1-5 IDs, programmatic verifiers.

## Start-level plan
1. Phase 0/1 workers: sandbox/runner/capture/canary; registry/verifiers/freeze; gate/stats/ledger/harvester/cycle; skill+command+docs.
2. Measure Baseline 0.
3. Schedule automation.

## Known next actions
- Create canary worker.
- Freeze suites.
- Measure Baseline 0.
- Schedule automation.
