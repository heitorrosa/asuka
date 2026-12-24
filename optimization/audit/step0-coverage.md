# Step 0 Coverage Audit - MISSION.md vs Full Campaign Prompt

Date: 2026-12-23
Scope: 1-to-1 coverage audit of `optimization/MISSION.md` against the full Harness RL Optimization Campaign prompt, mandatory before Phase 0.
Auditor: worker task t-my0uwn3d-6a9e.
Result: PASS after patching 3 omitted requirements (CTRL-08, CTRL-09, DEL-05).
ID inventory: 104 total = CTRL 9 + INV 12 + REF 4 + GATE 10 + BENCH 5 + METRIC 8 + ACT1 26 + ACT2 25 + DEL 5.

## Coverage table

| Prompt requirement area | Prompt requirements audited | Exact MISSION.md IDs | Coverage |
|---|---|---|---|
| Control and persistence | Permanent `optimization/` subsystem; zero-hand-wavy unique-ID enumeration; 1-to-1 coverage audit before Phase 0; STATE.md maintenance; transition/compaction re-read; machine-checkable gate assertions; evidence-only completion; Baseline 0 across frozen Tiers 1-4 dev + held-out before Act I; gated promotion with sandbox isolation | CTRL-01, CTRL-02, CTRL-03, CTRL-04, CTRL-05, CTRL-06, CTRL-07, CTRL-08, CTRL-09 | Complete (CTRL-08/CTRL-09 patched) |
| Immutable docs/references invariants | Asuka read-only router; read-shell restrictions; specialist role/permission split; board coordination contract; memo single-writer + cross-platform parity; question tool preserved; no omnipotent flattening/verifier weakening; no benchmark hints; invariant violation auto-revert + docs lockstep; immutable architecture/security + no telemetry hacking; lean cache-friendly runtime; no secrets | INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-12 | Complete |
| Reference design principles | Minimal human attention / durable inbox / timers / quiet outbox / bounds + curation (REF-01); DeepSeek no-sleep/no-wait/bounded-context discipline (REF-02); Orca CAS/heartbeat/circuit-breaker/lease/DAG/nudges (REF-03); audit every item in references/orca-arch/03-board-improvements.md and 04-memory-improvements.md against live code (REF-04) | REF-01, REF-02, REF-03, REF-04 | Complete |
| Mandatory Phase 0 / Phase 1 harness gates | Isolated sandbox/config/board/memo (GATE-01); verified headless canary + full transcript/trace/hook/board/token capture (GATE-02); deterministic reset/timeout/process/port teardown (GATE-03); 5+ trials median/p90 (GATE-04); Tier 0 239+ board tests + touched-plugin tests + check-doc-changes + no regressions (GATE-05); Tier 1 objective metrics (GATE-06); revert ledger (GATE-07); frozen dev/held-out splits incl. Tier 5 freeze (GATE-08); hierarchical dev+held-out gating (GATE-09); single-canary precondition (GATE-10) | GATE-01, GATE-02, GATE-03, GATE-04, GATE-05, GATE-06, GATE-07, GATE-08, GATE-09, GATE-10 | Complete |
| Five-tier benchmark suite | Tier 1 trivial fast-path + Hello World port 8080 (BENCH-01); Tier 2 medium single-lane tools/skills/cache (BENCH-02); Tier 3 hard multi-file full swarm workflow (BENCH-03); Tier 4 adversarial friction + ambiguous calibration (BENCH-04); Tier 5 frontier multi-wave DAG/autonomy/memory/research/compaction, all with held-out separation (BENCH-05) | BENCH-01, BENCH-02, BENCH-03, BENCH-04, BENCH-05 | Complete |
| Telemetry, verifiers, and trace-to-benchmark loop | Exact token/cache/overhead/budget accounting (METRIC-01); router/subagent turns + latency median/p90/max (METRIC-02); tool success/error/rejection/retry counts (METRIC-03); failure-signature counters across plugins/agents/config reads, read_shell rejections, board gate friction, question FP/FN, memo/compaction faults (METRIC-04); swarm/capability metrics (METRIC-05); programmatic ground-truth verifiers (METRIC-06); trace-to-benchmark harvester (METRIC-07); per-batch trace autopsy -> one falsifiable hypothesis loop (METRIC-08) | METRIC-01, METRIC-02, METRIC-03, METRIC-04, METRIC-05, METRIC-06, METRIC-07, METRIC-08 | Complete |
| Act I - Root-cause friction elimination | Agent prompt drift/deadlocks/stale routes/conflicting cadence/leaked research+Lean gates/path drift/soul-memory routing/thresholds/bloat/permissions (ACT1-01..11); read-shell schema/error feedback/tests (ACT1-12..14); board admissions/errors + Orca 03 audit (ACT1-15, ACT1-16); memo endpoint/compaction/SOUL fallback/frozen snapshots/handoff (ACT1-17..21); skills dedupe + cache prefix stability (ACT1-22, ACT1-23); Orca 04 memory audit + live-gap verification (ACT1-24, ACT1-25); prove primary bottleneck in multi-trial telemetry (ACT1-26) | ACT1-01, ACT1-02, ACT1-03, ACT1-04, ACT1-05, ACT1-06, ACT1-07, ACT1-08, ACT1-09, ACT1-10, ACT1-11, ACT1-12, ACT1-13, ACT1-14, ACT1-15, ACT1-16, ACT1-17, ACT1-18, ACT1-19, ACT1-20, ACT1-21, ACT1-22, ACT1-23, ACT1-24, ACT1-25, ACT1-26 | Complete |
| Act II - Capability expansion and frontier optimization | Tier 5 freeze/baseline (ACT2-01); board heartbeat/CAS lifecycle if not live (ACT2-02); DAG cycle detection/typed edges (ACT2-03); dispatch attempt records (ACT2-04); circuit breaker/anti-loop (ACT2-05); owner-token leases (ACT2-06); rotating logs (ACT2-07); digest stall visibility (ACT2-08); self-healing nudges (ACT2-09); memo/session SOUL freshness (ACT2-10); transcript recall (ACT2-11); skill curation/dreaming (ACT2-12); memory contracts (ACT2-13); operational server verification skill (ACT2-14); dispatch/DAG playbooks (ACT2-15); recovery playbooks (ACT2-16); self-optimization skill + slash command (ACT2-17); schema/pruning (ACT2-18); external research (ACT2-19); Tier 1-5 convergence gates (ACT2-20..24); docs lockstep (ACT2-25) | ACT2-01, ACT2-02, ACT2-03, ACT2-04, ACT2-05, ACT2-06, ACT2-07, ACT2-08, ACT2-09, ACT2-10, ACT2-11, ACT2-12, ACT2-13, ACT2-14, ACT2-15, ACT2-16, ACT2-17, ACT2-18, ACT2-19, ACT2-20, ACT2-21, ACT2-22, ACT2-23, ACT2-24, ACT2-25 | Complete |
| Permanent deliverables and recurrence | Permanent reusable optimization subsystem SKILL.md + commands (DEL-01); scheduled single-flight stateful automation + quiet outbox (DEL-02); keep automation active through Act I/II then transition to regression-watch (DEL-03); final report + ledger + compliance checklist (DEL-04); expose operational SKILL.md + commands/ slash command for cycle run, regression replay, real-world friction ingesting (DEL-05) | DEL-01, DEL-02, DEL-03, DEL-04, DEL-05 | Complete (DEL-05 patched) |

## ID-level checklist

### Control and persistence (9/9 present)
- [x] CTRL-01 permanent `optimization/` subsystem
- [x] CTRL-02 unique-ID enumeration with zero hand-wavy summarization
- [x] CTRL-03 1-to-1 audit of MISSION.md against full prompt before Phase 0
- [x] CTRL-04 STATE.md maintained every iteration
- [x] CTRL-05 MISSION/STATE re-read at phase/act transitions and post-compaction
- [x] CTRL-06 machine-checkable invariants/gates compiled into gate script
- [x] CTRL-07 final completion only with concrete evidence
- [x] CTRL-08 complete multi-trial Baseline 0 across frozen Tiers 1-4 dev + held-out before Act I (patched)
- [x] CTRL-09 gated promotion to target branch, candidate mutations isolated in sandbox worktree (patched)

### Immutable docs/references invariants (12/12 present)
- [x] INV-01 Asuka sole router, read-only permissions, no write/raw bash
- [x] INV-02 read-shell security restrictions preserved
- [x] INV-03 specialist role split and permission matrices
- [x] INV-04 board coordination contract and staged concurrency
- [x] INV-05 memo single-writer + Windows/Linux parity
- [x] INV-06 question tool never disabled/suppressed
- [x] INV-07 no swarm flattening or verifier weakening
- [x] INV-08 no benchmark hints/overfitting
- [x] INV-09 invariant violation = automatic failure/revert, docs lockstep
- [x] INV-10 immutable architecture/security, no telemetry reward-hacking
- [x] INV-11 lean, cache-friendly, bounded, token-efficient runtime
- [x] INV-12 no secrets in memo/repo/reports

### Reference design principles (4/4 present)
- [x] REF-01 minimal-human-attention quiet outbox/dreaming/curation
- [x] REF-02 DeepSeek no-sleep/no-wait/bounded-context discipline
- [x] REF-03 Orca CAS/heartbeat/circuit-breaker/DAG/nudges discipline
- [x] REF-04 audit orca-arch 03-board and 04-memory improvement roadmaps against live code

### Mandatory Phase 0 / Phase 1 harness gates (10/10 present)
- [x] GATE-01 isolated sandbox/config/board/memo
- [x] GATE-02 verified headless canary and full trace/hooks/board/token capture
- [x] GATE-03 deterministic reset/timeout/process/port teardown
- [x] GATE-04 5+ trials with median/p90
- [x] GATE-05 Tier 0 239+ board tests, touched-plugin tests, docs check, no regressions
- [x] GATE-06 Tier 1 objective metric gates
- [x] GATE-07 revert ledger with hypothesis/diff/trace/verdict
- [x] GATE-08 freeze dev + held-out splits including Tier 5 before Act II
- [x] GATE-09 hierarchical dev+held-out gating before promotion
- [x] GATE-10 single-canary precondition before full matrix

### Five-tier benchmark suite (5/5 present)
- [x] BENCH-01 Tier 1 trivial fast-path, Hello World port 8080
- [x] BENCH-02 Tier 2 medium single-lane inspection/debugging/editing
- [x] BENCH-03 Tier 3 hard multi-file full swarm workflow
- [x] BENCH-04 Tier 4 adversarial friction + ambiguous calibration
- [x] BENCH-05 Tier 5 frontier capability and long-horizon autonomy, held-out separation

### Telemetry, verifiers, and trace-to-benchmark loop (8/8 present)
- [x] METRIC-01 token/cache/overhead/budget accounting
- [x] METRIC-02 turns/round trips/latency median p90 max
- [x] METRIC-03 per-tool success/error/rejection/retry counts
- [x] METRIC-04 failure-signature counters (spelunking, shell rejections, board gates, question FP/FN, memo/compaction)
- [x] METRIC-05 swarm/capability metrics
- [x] METRIC-06 programmatic ground-truth verifiers
- [x] METRIC-07 trace-to-benchmark harvester
- [x] METRIC-08 per-batch trace autopsy -> one falsifiable hypothesis loop

### Act I - Root-Cause Friction Elimination (26/26 present)
- [x] ACT1-01 asuka.md alignment with other agents
- [x] ACT1-02 read-only Asuka read_shell acceptance deadlock
- [x] ACT1-03 stale disabled `explore` routing reference
- [x] ACT1-04 conflicting STATUS cadence
- [x] ACT1-05 research-specific Novelty/arXiv gate leakage
- [x] ACT1-06 mathematical-witness/Lean gate leakage and nonexistent scripts
- [x] ACT1-07 stale board paths
- [x] ACT1-08 contradictory soul_write vs memory_save routing
- [x] ACT1-09 blurry Tier 1 vs Tier 3 thresholds
- [x] ACT1-10 trim bloated duplicate agent prose
- [x] ACT1-11 restore asuka/opencode.json webfetch/websearch DENY
- [x] ACT1-12 read-shell schema/allowlist transparency
- [x] ACT1-13 read-shell categorized actionable rejection feedback
- [x] ACT1-14 read-shell unit tests
- [x] ACT1-15 board actionable admission/gate errors
- [x] ACT1-16 Orca 03 remaining live faults
- [x] ACT1-17 memo endpoint/token mismatch
- [x] ACT1-18 memo compaction append-vs-replace
- [x] ACT1-19 memo SOUL fallback when unreachable
- [x] ACT1-20 frozen session snapshots visible SOUL/memory writes
- [x] ACT1-21 subagent memo handoff lines/contracts
- [x] ACT1-22 grill-me vs grilling skills dedupe/descriptions
- [x] ACT1-23 prompt-cache prefix stability
- [x] ACT1-24 Orca 04 remaining live memory faults
- [x] ACT1-25 verify live resolved vs open Orca 03/04 gaps before claiming
- [x] ACT1-26 prove primary bottleneck in multi-trial telemetry

### Act II - Capability Expansion and Frontier Optimization (25/25 present)
- [x] ACT2-01 freeze Tier 5 dev/held-out and capture baseline
- [x] ACT2-02 board heartbeat/lifecycle reconciliation
- [x] ACT2-03 DAG cycle detection + typed dependency edges
- [x] ACT2-04 per-attempt dispatch records
- [x] ACT2-05 circuit-breaking/anti-loop hooks
- [x] ACT2-06 owner-token lock leases
- [x] ACT2-07 configurable rotating logs
- [x] ACT2-08 live stall visibility in board_digest
- [x] ACT2-09 actionable self-healing nudge loops
- [x] ACT2-10 dynamic in-session SOUL/memory freshness
- [x] ACT2-11 transcript recall/search bounded
- [x] ACT2-12 automated skill curation/dreaming
- [x] ACT2-13 clean subagent memory contracts
- [x] ACT2-14 operational local service/server verification skill
- [x] ACT2-15 fast single-lane vs multi-wave DAG orchestration skills
- [x] ACT2-16 recovery/rework playbooks
- [x] ACT2-17 persistent self-optimization/eval-loop skill + command
- [x] ACT2-18 tool schemas + bounded context/tool-result pruning
- [x] ACT2-19 targeted external research, fold only empirically proven invariant-compliant techniques
- [x] ACT2-20 Tier 1 convergence on dev + held-out
- [x] ACT2-21 Tier 2 convergence on dev + held-out
- [x] ACT2-22 Tier 3 convergence on dev + held-out
- [x] ACT2-23 Tier 4 convergence on dev + held-out
- [x] ACT2-24 Tier 5 convergence on dev + held-out
- [x] ACT2-25 docs lockstep + check-doc-changes green

### Permanent deliverables and recurrence (5/5 present)
- [x] DEL-01 permanent reusable optimization subsystem
- [x] DEL-02 scheduled single-flight stateful automation + quiet outbox
- [x] DEL-03 keep automation active through Act I/II then regression-watch cadence
- [x] DEL-04 final comprehensive experimental report + compliance checklist
- [x] DEL-05 operational SKILL.md + commands/ slash command for cycle run, regression replay, real-world friction ingestion (patched)

## Omissions found and patched

1. Baseline 0 before Act I was implied by GATE-08/STATE next actions but had no explicit Control and persistence requirement. Patched as CTRL-08: "Record a complete multi-trial Baseline 0 across the frozen Tiers 1-4 development and held-out suites before Act I."
2. Promotion isolation/gating had no explicit Control and persistence requirement (GATE-07/09 covered evaluation/revert). Patched as CTRL-09: "Promote verified winning commits to the target branch only after full multi-trial development and held-out gating; keep candidate mutations isolated in the sandbox worktree until then."
3. Operational SKILL.md and commands/ slash command actions were partially covered by DEL-01/ACT2-17 but lacked explicit cycle/replay/friction-ingestion responsibilities. Patched as DEL-05: "Expose via the dedicated operational SKILL.md and commands/ slash command: run an optimization cycle, replay regressions, and ingest newly observed real-world friction traces into candidate benchmark tasks."

All three omissions were patched in `optimization/MISSION.md` on 2026-12-23 without deleting or rewording any existing ID. No remaining gaps found.
