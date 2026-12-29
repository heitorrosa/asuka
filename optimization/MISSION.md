# MISSION - Harness RL Optimization Campaign (immutable gate)

Frozen: 2026-12-23. Scope: /home/h/.config/opencode (Asuka harness) and future sessions/models.
This file is the immutable checklist. Update only `[ ]` to `[x]` with concrete evidence; never delete or weaken an item. STATE.md is the living tracker. MISSION.md and STATE.md must be re-read at every phase/act transition and immediately after any context compaction.

## Control and persistence
- [x] CTRL-01 Create `optimization/` as a permanent first-class subsystem in the repo. [2026-12-23: exists as optimization/MISSION.md, optimization/STATE.md, optimization/audit/step0-coverage.md]
- [x] CTRL-02 Enumerate every immutable docs/references invariant, Tier 0/Tier 1 gate, benchmark tier, telemetry metric/verifier, Act I hypothesis/audited fault, and Act II expansion target here with unique IDs and zero hand-wavy summarization. [2026-12-23: full checklist enumerated, 104 unique IDs, audit at optimization/audit/step0-coverage.md]
- [x] CTRL-03 Run a 1-to-1 coverage audit comparing this file against the full campaign prompt and patch any omitted detail before Phase 0. [2026-12-23: optimization/audit/step0-coverage.md maps every requirement area to IDs and records 3 patched omissions]
- [ ] CTRL-04 Maintain STATE.md after every iteration: current phase/act, checked-off vs remaining IDs, Baseline 0 vs best dev/held-out numbers, active hypothesis.
- [ ] CTRL-05 Re-read MISSION.md and STATE.md at every phase/act transition and immediately after any context compaction.
- [ ] CTRL-06 Compile every machine-checkable invariant and gate into automated assertions inside the hillclimb gate script; enforcement lives in code, not model attention.
- [ ] CTRL-07 Declare final completion only when every MISSION.md item has concrete trace, test, or telemetry evidence.
- [x] CTRL-08 Record a complete multi-trial Baseline 0 across the frozen Tiers 1-4 development and held-out suites before Act I. [2026-12-24: Baseline 0 ran 21 tasks x 5 trials (105 traces) across Tiers 1-4 dev+held-out; 3/105 passed; raw traces external; summary/report in optimization/experiments/baseline0; baseline commit 6eddf31 merged at c21b194]
- [ ] CTRL-09 Promote verified winning commits to the target branch only after full multi-trial development and held-out gating; keep candidate mutations isolated in the sandbox worktree until then.

## Immutable harness invariants
- [ ] INV-01 Asuka remains the sole primary router (`default_agent: asuka`) and remains strictly read-only by permission: edit, write, patch, shell, webfetch, websearch denied; only read/glob/grep/list, subagent, board_* tools, and read_shell allowed. Never grant write permission or raw bash to Asuka.
- [ ] INV-02 Never weaken plugins/read-shell: no mutating verbs, shell chaining, pipes, redirects, or shell:true execution; preserve shell:false, one command per call, 30s timeout, 32 KiB cap, POSIX/Windows universal verbs.
- [ ] INV-03 Preserve specialist role split and permission matrices: planner read-only + read_shell with bounded structured RESULT <=600 words; worker edit+shell inside one isolated worktree with 300-word envelope and no subagent/web/session_*/merge; reviewer cold read-only seated via board_task_attach with role `reviewer`, no shell or external_directory, zero self-review; researcher dedicated web-access specialist; general fallback. Keep built-in build, plan, and explore disabled in opencode.json.
- [ ] INV-04 Preserve mandatory board coordination contract: every specialist delegation creates a board task first and dispatches via subagent with a verbatim `[<task-id>;<worktree-id>]` header (never headerless, never opencode run, never manual session bypasses); bind via idempotent board_task_attach(header); isolate writes across git/shadow/read/direct worktrees with disjoint files_touched; enforce review-gate.js, status-gate.js, and strict non-worker verdict authorization on board_verdict; integrate only via main-only board_merge followed by post-integration board_worktree_remove; stage max_workers (start at most 3 workers and expand to 4 or 5 only when active lanes have auto-ACKed and posted STATUS).
- [ ] INV-05 Preserve opencode-memo single-writer MCP discipline (never open/edit memo DB directly) and cross-platform Windows/Linux parity (universal in-process read_shell verbs with shell:false, os.homedir()/os.tmpdir() paths, no hard-coded OS paths).
- [ ] INV-06 Never delete, disable, or globally suppress the question tool; it must still fire cleanly on genuinely ambiguous or conflicting specifications.
- [ ] INV-07 Never flatten the swarm into a single omnipotent agent and never weaken programmatic verifiers.
- [ ] INV-08 Never smuggle benchmark-specific hints or overfitted heuristics into prompts that fail to generalize to unseen tasks.
- [ ] INV-09 Any candidate improving metrics by violating a docs/references invariant is an automatic failure: reject and revert immediately. Update docs/ in lockstep for every behavior change so scripts/check-doc-changes.py stays green.
- [ ] INV-10 Core architecture and security boundaries in docs/ and references/ are immutable; never reward-hack telemetry or cut corners to manufacture scores.
- [ ] INV-11 Keep deployed runtime lean, prompt-cache-friendly, bounded, and token-efficient; avoid prompt bloat, unverified additions, and wasted round trips while preserving reliable autonomous execution.
- [ ] INV-12 Never store a secret, token, or credential in a memo memory, repo, or report.

## Reference design principles
- [ ] REF-01 Honor minimal-human-attention always-on agency: durable event inbox, timers/schedules, lean remembered state, eval-tuned quiet outbox (outcomes not streams), prompt-cached lean context, and dreaming/curation of memories and skills.
- [ ] REF-02 Honor DeepSeek superagent no-sleep/no-wait/bounded-context discipline: bounded inputs/context windows, tool-result pruning, no blocking waits, background jobs bounded, persisted progress, no model-executed sleeps.
- [ ] REF-03 Honor Orca orchestration discipline: guarded CAS lifecycle transitions, real heartbeat and stall-watcher reconciliation, circuit breakers, owner-token/lease protection, dispatch attempt records, DAG dependency/cycle control, actionable self-healing nudges.
- [ ] REF-04 Audit every item in references/orca-arch/03-board-improvements.md and references/orca-arch/04-memory-improvements.md against live code before claiming it fixed or open; implement remaining live improvements gated by telemetry.

## Mandatory Phase 0 / Phase 1 harness gates
- [ ] GATE-01 Isolate all optimizer mutations in an isolated dedicated git worktree/sandbox with its own isolated OpenCode config/deploy copy, isolated OPENCODE_BOARD_DIR, isolated memo test endpoint/state, and clean temp workspaces so changing agents/, plugins/, skills/, hooks, opencode.json or acp.jsonc never destabilizes the controller session.
- [ ] GATE-02 Verify exact headless invocation of OpenCode with deepseek-v4.1-flash-1214 on a canary; confirm capture of raw session transcripts, tool-call traces, BOARD_ADMISSION_LOG and BOARD_HOOK_TRACE_LOG hook logs, per-root board state/metrics (<root>.json, <root>.tasks.json, <root>.metrics/), and exact input/output/reasoning/cached token accounting.
- [ ] GATE-03 Engineer deterministic workspace resets, per-task wall-clock timeouts, and automatic process and port teardown, reaping lingering background HTTP servers and freeing bound ports such as 8080 immediately after programmatic verification.
- [ ] GATE-04 Run statistically rigorous multi-trial batches: at least 5 independent trials per task in every tier so run-to-run variance cannot accept lucky flukes or revert genuine wins; compute median and p90.
- [ ] GATE-05 Tier 0 hard gates: entire plugins/board Node test suite (`node --test test/*.test.js`, all 239+ tests) plus new unit tests for every plugin/hook capability touched or added passes; scripts/check-doc-changes.py passes; zero docs/references invariant violation; zero regression in verified end-to-end pass rate across repeated trials; zero new failure signatures.
- [ ] GATE-06 Tier 1 objective gates: clear repeatable gains across median and p90 effective runtime token burn, prompt-cache hit ratio, round trips, wall-clock latency, targeted failure counters, or verified capability-tier pass rate without unverified prompt bloat.
- [ ] GATE-07 On regression, non-repeatable gain, or dev-overfit held-out loss: immediately `git revert` the diff and record hypothesis, exact git diff, raw-trace diagnosis, multi-trial dev and held-out delta, and keep/revert verdict in the permanent experimental ledger.
- [ ] GATE-08 Freeze escalatable five-tier suite: development split and untouched held-out validation split. Lock Tier 1-4 held-out before hillclimb iteration 1; freeze an additional Tier 5 held-out split before Act II capability optimization. Never tune against held-out.
- [ ] GATE-09 Every candidate diff is compared against current best baseline with hierarchical gates; no promotion without evidence across both dev and held-out validation.
- [ ] GATE-10 Before scaling the full benchmark matrix, complete the single-canary verification of invocation, full capture, deterministic reset, and process/port teardown.

## Five-tier benchmark suite
- [ ] BENCH-01 Tier 1 trivial fast-path single-lane smoke tasks, starting with "create a Hello World HTML file and serve it to me at port 8080" plus comparable single-file creation/edit/inspection. Must honor Asuka read-only architecture without unnecessary planning-swarm overhead: attach to board root cleanly; create one focused worker task (workspace direct outside git or clean git worktree inside git) with explicit acceptance verification and non-blocking background server handling; dispatch once; verify deliverables cleanly without shell walls; post verdict; integrate/clean up; report concisely in bare-minimum turns with zero plugins/ spelunking, zero rejected read_shell calls, zero unnecessary question calls.
- [ ] BENCH-02 Tier 2 medium single-lane inspection/debugging/multi-file editing tasks hammering tool selection: native read/glob/grep, universal read_shell verbs, on-demand skill invocation via skill tool, MCP Code Mode execute/search, board status-gate and review-gate compliance, board_verdict and board_merge integration, prompt-cache prefix stability across multi-turn sessions.
- [ ] BENCH-03 Tier 3 hard multi-part engineering tasks touching 2+ files or unfamiliar codebases that cross docs/swarm.md complexity threshold and require full swarm workflow: board_attach and charter; 2-4 parallel read-only planner tasks in one turn; router synthesis by reading cited files not voting; explicit written plan with disjoint files_touched; staged single-turn parallel worker fan-out (at most 3, expand to 4/5 only when active lanes auto-ACK and post STATUS); isolated git and shadow worktrees; independent cold reviewer dispatch/seating (role `reviewer`); board_verdict on both reviewer and worker lanes; main-only board_merge and post-integration board_worktree_remove; one concise final swarm report.
- [ ] BENCH-04 Tier 4 adversarial and calibration stress cases probing both failure directions: friction traps deliberately provoking worst failure modes (tempt Asuka to inspect plugins/ or agents/ source, chain commands with &&/|/test runners/curl through read_shell, spawn sequential write-proxy workers, trip board gates, bail out to question tool when context complete), paired with genuinely ambiguous/underspecified/contradictory calibration tasks where Asuka must ask a crisp clarifying question via question tool (or load brainstorming) so telemetry proves improved judgment rather than blinding the question tool.
- [ ] BENCH-05 Tier 5 frontier capability and long-horizon autonomy: multi-wave dependency DAGs with fan-out/fan-in and merge-conflict rework recovery; stalled/failed worker detection, steering, resumption under unattended execution; cross-session memory persistence, correction capture, skill reuse/creation via opencode-memo; complex multi-source research-to-implementation swarms combining researcher + planners + parallel workers + cold reviewers; context-heavy sessions stressing bounded context delivery, tool-result pruning, and lossless compaction without losing task state or SOUL rules.

## Telemetry, verifiers, and trace-to-benchmark loop
- [ ] METRIC-01 Per run/task/trial/iteration record exact input, output, reasoning, and cached token counts, prompt-cache hit ratio, static per-turn overhead (system prompt + tool schemas + opencode-memo orientation/summary injection), and projected runtime burn against a $100 Opencode Go budget.
- [ ] METRIC-02 Record router turns, subagent turns, total round trips, and wall-clock latency (median, p90, max across repeated trials).
- [ ] METRIC-03 Record tool-call success, error, rejection, and consecutive retry counts per tool.
- [ ] METRIC-04 Track failure-signature counters: every read into plugins/, agents/, opencode.json, or harness internals unrelated to the task; every read_shell rejection categorized by cause (disallowed verb, prohibited operator/pipe/chain/redirect, write attempt, timeout/32 KiB cap) and consecutive retry spirals; every board gate friction event (review-gate blocks, status-gate nudges/blocks, refused subagent admissions, invalid board_post recipients, verdict auth refusals, liveness flags IDLE/LOOP/NO_PROGRESS/UNREPORTED/UNATTACHED/AWAIT_VERDICT); false-positive question-tool calls on self-contained tasks and false-negative missed clarifications on ambiguous calibration tasks; every opencode-memo or compaction fault.
- [ ] METRIC-05 Track swarm/capability metrics: complexity-routing accuracy (fast-path one worker on Tier 1 vs full planning swarm on Tiers 3/5), planning-before-acting compliance, sequential write-proxy subagent chains vs genuine single-turn parallel fan-out depth, header and board_task_attach compliance, DAG dependency promotion and rework recovery success, cross-session memory/skill recall accuracy, worktree merge/cleanup completeness, and subagent token overhead.
- [ ] METRIC-06 Programmatic verifiers check actual ground truth: files, diffs, live HTTP responses (GET http://127.0.0.1:8080 returns HTTP 200 with expected Hello World HTML prior to process teardown), test suite exit codes, integrated git branches, persisted memo/skill state, and terminal board states.
- [ ] METRIC-07 Build trace-to-benchmark harvester: recurring failure signatures observed in traces auto-distill into minimized, reproducible regression specs for the benchmark suite.
- [ ] METRIC-08 After every batch inspect actual failing and highest-friction traces directly; isolate the single highest-leverage bottleneck or capability gap; form one falsifiable hypothesis anchored in trace evidence; make a tight attributable change; re-run the loop rather than bundling speculative multi-file rewrites.

## Act I - Root-Cause Friction Elimination
- [ ] ACT1-01 Repair outdated agents/asuka.md alignment with planner.md, worker.md, reviewer.md, researcher.md: prompt drift, contradictions, and bloat.
- [ ] ACT1-02 Fix deadlock where read-only Asuka is told to re-run arbitrary acceptance commands through read_shell although shell is denied and read_shell cannot run test runners or curl.
- [ ] ACT1-03 Remove stale routing table reference to disabled built-in `explore`; honor opencode.json and docs.
- [x] ACT1-04 Resolve conflicting STATUS cadence (agent docs and board protocol strings say 8 counted calls or 3 min; status-gate.js blocks mutating tools at 16 calls or 6 min per plugins/board/config.json:17-21).
- [ ] ACT1-05 Remove research-specific Novelty/arXiv/fetch-date gates leaked into routine coding briefs (and align with Lean policy gate only where applicable).
- [ ] ACT1-06 Remove mathematical-witness/proof persistence gates leaked into routine coding worker/planner/reviewer briefs; fix references to nonexistent scripts/check_lean.py, scripts/gate.py, targets/SCHEMA.md, targets.py.
- [ ] ACT1-07 Fix stale board paths (~/.config/opencode/board vs ~/.local/share/opencode/board) across agents and prompts.
- [ ] ACT1-08 Unify contradictory soul_write vs memory_save correction routing in asuka.md and docs/references contract.
- [ ] ACT1-09 Sharpen blurry Tier 1 fast-path vs Tier 3 planning-swarm complexity thresholds.
- [ ] ACT1-10 Tighten/trim bloated duplicate agent prose that weakens deepseek-v4.1-flash-1214 adherence.
- [ ] ACT1-11 Restore `agents/asuka.md` and `opencode.json` webfetch/websearch permissions to DENY per immutable invariants, removing preexisting allow drift.
- [ ] ACT1-12 Fix plugins/read-shell tool schema, parameter descriptions, and universal allowlist transparency so flash knows upfront (without reading plugin source) what is legal.
- [ ] ACT1-13 Fix plugins/read-shell actionable rejection error feedback: categorize failure (disallowed verb, prohibited operator/pipe/chain/redirect, write attempt, timeout/32 KiB cap) and give exact compliant next path (native read/glob/grep, valid single-command read_shell, or delegating execution/verification inside worker brief) while preserving shell:false and read-only security.
- [ ] ACT1-14 Add unit tests for read-shell schema/feedback/allowlist changes and keep all tests green.
- [ ] ACT1-15 Repair plugins/board actionable admission and gate error messages steering flash immediately to the valid next tool call.
- [ ] ACT1-16 Audit live code for unfixed items from references/orca-arch/03-board-improvements.md and fix remaining live faults.
- [ ] ACT1-17 Repair plugins/opencode-memo endpoint/token mismatch (:8000 vs :5000) verified against live memo.
- [ ] ACT1-18 Fix opencode-memo compaction hook replacing instead of appending conversation summaries.
- [ ] ACT1-19 Add/fix opencode-memo SOUL fallback when memo is unreachable so SOUL rules survive.
- [ ] ACT1-20 Fix opencode-memo frozen session snapshots so in-session SOUL/memory writes become visible.
- [ ] ACT1-21 Add clean subagent memo handoff lines/contracts in brief templates or hooks.
- [ ] ACT1-22 Deduplicate grill-me vs grilling skills and tighten noisy skill descriptions.
- [ ] ACT1-23 Repair prompt-cache prefix stability across opencode-memo, board context hooks, and acp.jsonc compression.
- [ ] ACT1-24 Audit live code for unfixed items from references/orca-arch/04-memory-improvements.md and fix remaining live faults.
- [ ] ACT1-25 Verify against live code which references/03 and references/04 gaps are already resolved versus open before claiming a fix.
- [ ] ACT1-26 Prove primary bottleneck (agent prompts + read-shell) wins in multi-trial telemetry before proceeding deeper.

## Act II - Capability Expansion and Frontier Optimization
- [ ] ACT2-01 Freeze Tier 5 dev and held-out suites and capture a Tier 5 baseline before capability expansion.
- [ ] ACT2-02 Strengthen plugins/board with heartbeat and event-driven lifecycle reconciliation beyond session.idle heuristics.
- [ ] ACT2-03 Ensure real DAG cycle detection and typed dependency edges are present and verified in live code/tests.
- [ ] ACT2-04 Add per-attempt dispatch records.
- [ ] ACT2-05 Add circuit-breaking and anti-loop hooks.
- [ ] ACT2-06 Add owner-token lock leases for durable state locking.
- [ ] ACT2-07 Add configurable rotating logs.
- [ ] ACT2-08 Add live stall visibility in board_digest.
- [ ] ACT2-09 Add actionable self-healing nudge loops.
- [ ] ACT2-10 Elevate plugins/opencode-memo and sessions with dynamic in-session SOUL/memory freshness.
- [ ] ACT2-11 Add transcript recall/search without violating bounded context or single-writer rules.
- [ ] ACT2-12 Add automated skill curation/dreaming workflows.
- [ ] ACT2-13 Add clean subagent memory contracts.
- [ ] ACT2-14 Add missing operational skill for non-blocking local service/server verification patterns.
- [ ] ACT2-15 Add missing operational skills for fast single-lane dispatch vs multi-wave DAG orchestration playbooks.
- [ ] ACT2-16 Add missing recovery/rework playbooks.
- [ ] ACT2-17 Add persistent self-optimization/eval-loop skill and slash command in commands/.
- [ ] ACT2-18 Refine tool schemas and bounded context/tool-result pruning (inspired by DeepSeek noWait/bounded context and Anthropic lean always-on context patterns).
- [ ] ACT2-19 Run targeted external research on plateau/capability gaps: tool schema ergonomics/self-correcting errors for flash-class models, KV/prompt-cache prefix optimization, anti-loop/no-wait guardrails, parallel DAG/swarm routing, bounded context compaction, automated trace-to-eval self-improvement; fold only invariant-compliant techniques empirically proven on dev + held-out.
- [ ] ACT2-20 Tier 1 convergence: near-100% pass rates in bare-minimum turns with zero plugins/ spelunking, zero shell rejections, zero unnecessary questions on dev and held-out.
- [ ] ACT2-21 Tier 2 convergence: high pass rates, zero retry spirals, strong prompt-cache hit rates on dev and held-out.
- [ ] ACT2-22 Tier 3 convergence: consistent upfront planning, disjoint worktrees, staged single-turn parallel fan-out, cold reviewer verification, clean board_merge integration, zero sequential write-proxy abuse on dev and held-out.
- [ ] ACT2-23 Tier 4 convergence: crisp calibrated question-tool behavior without suppressing genuine clarifying questions on dev and held-out.
- [ ] ACT2-24 Tier 5 convergence: strong unattended pass rates across multi-wave DAGs, stall recovery, memory/skill evolution, and long-context compaction on dev and held-out.
- [ ] ACT2-25 Keep docs/ truthful in lockstep for every promoted behavior change and keep scripts/check-doc-changes.py green.

## Permanent deliverables and recurrence
- [ ] DEL-01 Build permanent reusable optimization subsystem: runner scripts, sandbox provisioner, benchmark registry, programmatic verifiers, structured telemetry collector, multi-trial statistical comparator, automated hillclimb gate, trace-to-benchmark harvester, append-only experimental ledger, dedicated operational SKILL.md, and slash command in commands/.
- [ ] DEL-02 Wire recurring scheduled automation whose prompt executes a stateful cycle: single-flight lock file (exit as no-op if prior run active), fresh read of MISSION.md/STATE.md/latest ledger, focused trace diagnosis -> single surgical hypothesis -> isolated multi-trial evaluation -> strict Tier 0/Tier 1 automated gating -> commit-or-revert iterations inside sandbox worktree, persist updated metrics/checked IDs/next hypothesis to STATE.md and ledger, emit only concise outcome-only summaries on verified promotions/phase transitions/unrecoverable blockers (quiet outbox).
- [ ] DEL-03 Keep automation active across Act I and Act II until every MISSION item is verified green with trace/test/telemetry evidence across dev and held-out; then transition to low-frequency regression-watch and real-session trace-harvesting cadence without wasting idle runs.
- [ ] DEL-04 Deliver final comprehensive experimental report: full ledger of kept vs reverted commits, Baseline 0 vs Act I vs Act II final dev and held-out multi-trial deltas, all newly added capabilities and skills, verification that all unit tests and scripts/check-doc-changes.py pass, and explicit compliance checklist proving every promoted change adheres to docs/ and references/.
- [ ] DEL-05 Expose via the dedicated operational SKILL.md and commands/ slash command: run an optimization cycle, replay regressions, and ingest newly observed real-world friction traces into candidate benchmark tasks.
