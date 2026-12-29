# Optimization Harness

The permanent self-optimization subsystem for the Asuka harness. It turns observed trace friction into one falsifiable hypothesis, evaluates that hypothesis in an isolated sandbox with repeated trials, gates the result on Tier 0 and Tier 1, and either commits the change or reverts it. Every hypothesis and verdict is recorded in an append-only ledger so the campaign survives sessions, models and context compaction.

## Layout

All subsystem files live under `optimization/`:

| Path | Role |
| --- | --- |
| `optimization/MISSION.md` | Immutable numbered checklist. Update only `[ ]` to `[x]` with concrete evidence; never delete or weaken an item. |
| `optimization/STATE.md` | Living tracker: current phase/act, checked vs remaining IDs, Baseline 0 vs best dev/held-out numbers, active hypothesis. |
| `optimization/audit/step0-coverage.md` | 1-to-1 coverage audit mapping the campaign requirements to MISSION IDs. |
| `optimization/ledger.jsonl` | Append-only experimental ledger: hypothesis, diff, trial deltas and verdict. |
| `optimization/harness/` | `sandbox.py`, `runner.py`, `capture.py`, `canary.py`, `memo_stub.py`. |
| `optimization/benchmark/` | `registry.json`, `fixtures.py`, `verifiers.py`, `freeze.py`. |
| `optimization/lib/` | `stats.py`, `ledger.py`, `gate.py`, `harvest.py`, `cycle.py`. |
| `optimization/cli.py` | Command-line entry point. |
| `optimization/tests/` | Unit tests for the subsystem. |

The subsystem is Python 3 standard library only. Invoke it as `python3 optimization/cli.py` on POSIX and `python optimization/cli.py` on Windows, the same convention as the scripts in `scripts/` ([development.md](development.md)).

## CLI

The entry point is `python3 optimization/cli.py` (`python optimization/cli.py` on Windows). Subcommands:

| Subcommand | Purpose |
| --- | --- |
| `baseline` | Measure the current baseline over the requested benchmark tiers. |
| `trial` | Run trial evaluation for a candidate. |
| `gate` | Apply the Tier 0 and Tier 1 gates to a candidate. |
| `compare` | Compare base and candidate trial output. |
| `harvest` | Turn observed failure signatures into benchmark tasks. |
| `ledger-verify` | Verify the integrity of the append-only ledger. |
| `cycle-status` | Report the current cycle state. |
| `cycle-check-lock` | Check the single-flight cycle lock. |

Real examples:

```
python3 optimization/cli.py baseline --repo <dir> --out <dir> --trials 5 --tiers 1-4
python3 optimization/cli.py gate --repo <dir> --base-ref <sha> --candidate-ref <sha> --base-out <dir> --candidate-out <dir> --ledger optimization/ledger.jsonl
```

On Windows use `python` in place of `python3` and Windows paths.

## Isolation model

Every candidate runs in a dedicated git worktree or sandbox copy with its own isolated:

- `OPENCODE_CONFIG_DIR`
- `OPENCODE_BOARD_DIR`
- `BOARD_ADMISSION_LOG` (log-path override only)
- `BOARD_HOOK_TRACE_LOG` (log-path override only)
- memo test endpoint and state

The live config is never destabilized: candidate mutations to agents, plugins, skills, hooks, `opencode.json` or `acp.jsonc` stay inside the sandbox. Board state is per root (`<root>.json`, `<root>.tasks.json`, `<root>.metrics/`) and the environment path overrides above follow [configuration.md](configuration.md) and [board.md](board.md). Memo keeps its single-writer contract through its own tools ([memory.md](memory.md)); the sandbox uses its own test endpoint/state via `optimization/harness/memo_stub.py`.

Runs use deterministic workspace resets, per-task wall-clock timeouts, and automatic process-group and port teardown. A verification server, for example the Tier 1 Hello World server on port 8080, is reaped and its port freed immediately after the programmatic HTTP check, leaving no lingering servers.

## Telemetry and trials

Every task is measured with at least 5 independent trials so run-to-run variance cannot accept a lucky fluke or revert a genuine win; results are reported with median and p90. The telemetry contract (MISSION METRIC-01 through METRIC-06) records:

- exact input, output, reasoning and cached token accounting, effective burn, prompt-cache hit ratio, static per-turn overhead and budget projection;
- router and subagent turns, total round trips, and wall-clock latency as median, p90 and max;
- per-tool success, error, rejection and consecutive retry counts;
- failure signatures: unrelated reads into `plugins/`, `agents/`, `opencode.json` or harness internals, `read_shell` rejections by cause, board gate friction and liveness flags, question false positives/negatives, memo and compaction faults;
- swarm and capability metrics: complexity routing, planning compliance, fan-out shape, header and `board_task_attach` compliance, DAG promotion and rework recovery, memory/skill recall, worktree merge/cleanup, subagent token overhead;
- programmatic verifier ground truth: files, diffs, live HTTP 200 responses, test suite exit codes, integrated git branches, and persisted memo/skill/board state.

## Five-tier benchmark suite

Each tier has a development split and a frozen, untouched held-out validation split. Never tune against held-out. Tiers 1-4 are frozen before hillclimb iteration 1; Tier 5 is drafted now and frozen in Act II (MISSION BENCH-01 through BENCH-05, GATE-08).

| Tier | Focus |
| --- | --- |
| Tier 1 | Fast-path trivial smoke tasks, starting with creating a Hello World HTML file and serving it on port 8080; single lane, minimal turns, no `plugins/` spelunking, no unnecessary question calls. |
| Tier 2 | Multi-file inspection and editing with native tools, on-demand skills, board gates, and prompt-cache prefix stability. |
| Tier 3 | Hard multi-part swarm work with planners, staged parallel workers in disjoint worktrees, cold reviewer verification, and clean `board_merge` integration. |
| Tier 4 | Adversarial friction traps paired with genuinely ambiguous calibration tasks, probing both false-positive and false-negative question behavior. |
| Tier 5 | Long-horizon autonomy: multi-wave dependency DAGs, stalled-worker recovery, cross-session memory and skill reuse, research-to-implementation swarms, bounded context and lossless compaction. |

## Gate policy

A candidate is gated against the current best baseline on both the development and held-out splits (MISSION GATE-05 through GATE-09, CTRL-06).

- **Tier 0** must be green: all board Node tests (320, 315 pass, 0 fail, 5 skipped), run with `cd plugins/board && node --test test/*.test.js` ([development.md](development.md)); `scripts/check-doc-changes.py` (`python3 scripts/check-doc-changes.py` on POSIX, `python scripts/check-doc-changes.py` on Windows); every immutable invariant in `docs/` and `references/`; zero pass-rate regression and zero new failure signatures.
- **Tier 1** requires repeatable gains across median/p90 token burn, prompt-cache hit ratio, round trips, latency, failure counters, or capability pass rate, without unverified bloat.
- Every hypothesis, diff, trial delta and verdict goes into the append-only `optimization/ledger.jsonl`.
- On regression, a non-repeatable gain, or held-out overfit, `git revert` the candidate diff and record the result. A single trial never promotes a change.

## Immutable boundaries

The optimizer must preserve the harness invariants recorded in `optimization/MISSION.md` (INV-01 through INV-12) and the contracts in the docs:

- `asuka` remains the sole primary router and `default_agent`, with no write, edit, patch or shell permission. Never grant those; it keeps reads, `read_shell`, `subagent` and board coordination, and the global `webfetch`/`websearch` allow in `opencode.json:35-46` applies to the router. The optimization harness itself is advisory/research tooling and grants no permissions ([agents.md](agents.md), [configuration.md](configuration.md)).
- Never weaken `plugins/read-shell`: read-only `node:fs` verbs in-process plus native `rg`, `git` read subcommands and `node --check` via `spawn(shell:false)`, one command per call, 10s default / 30s max timeout, 32 KiB output cap, no pipes, chains, redirects or mutating verbs (`plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`; [architecture.md](architecture.md), [development.md](development.md)).
- Specialist roles and permission matrices stay intact: planner read-only, worker scoped to one isolated worktree, reviewer cold read-only seat with no self-review, researcher web specialist, general fallback. Built-in `build`, `plan` and `explore` remain disabled ([agents.md](agents.md), [configuration.md](configuration.md)).
- All delegation uses a board task first, the verbatim `[<task-id>;<worktree-id>]` header on the first prompt line, and `board_task_attach(header)` as the first call. Never use `opencode run` or a headerless dispatch ([agents.md](agents.md), [swarm.md](swarm.md), [board.md](board.md)).
- Review-gate, status-gate, verdict authorization (never the task's own worker), main-only `board_merge`, and worktree isolation stay intact ([board.md](board.md), [swarm.md](swarm.md)).
- Memo stays single-writer: never open, edit or shell out to its database; use memo tools and never store a secret, token or credential in a memory, repo, ledger or report ([memory.md](memory.md)).
- The `question` tool is never disabled or suppressed; it must still fire cleanly on genuinely ambiguous or conflicting specifications (MISSION INV-06).
- No benchmark-specific hints or overfitted heuristics in prompts (MISSION INV-08).
- Architecture and security boundaries in `docs/` and `references/` are immutable; docs update in lockstep with every behavior change so `scripts/check-doc-changes.py` stays green, and telemetry is never reward-hacked (MISSION INV-09, INV-10).

The design principles the campaign targets are summarized in MISSION REF-01 through REF-04: lean always-on agency with an event loop and quiet outbox (`references/anthropic/01-always-on-agents.md`), bounded no-wait discipline (`references/dsh-superagent/01-architecture.md`), guarded orchestration, leases and self-healing (`references/orca-arch/03-board-improvements.md`), and memory/context improvements (`references/orca-arch/04-memory-improvements.md`). Further context for control, coordination and governance comes from `references/metr/01-anthropic-control-assessment.md`, `references/anthropic/02-patterns-and-problems-in-emerging-multiagent-systems.md`, `references/anthropic/03-multi-agent-political-economy.md` and `references/anthropic/04-political-economy-of-multi-agent-governance.md`; see [README.md](README.md) for the full table.

## Automation cadence

Recurring scheduled runs execute one stateful cycle at a time (MISSION DEL-02, DEL-03):

1. Acquire the single-flight lock; if another run holds it, exit as a no-op without touching state. The CLI exposes `cycle-check-lock` and `cycle-status`.
2. Re-read `optimization/MISSION.md`, `optimization/STATE.md` and the latest `optimization/ledger.jsonl` entries fresh at the start of every cycle, at phase/act transitions, and immediately after any context compaction (MISSION CTRL-04, CTRL-05).
3. Run one trace -> hypothesis -> isolated multi-trial eval -> gate -> commit/revert block. Diagnose the single highest-leverage bottleneck from real traces, form one falsifiable hypothesis, make a tight attributable change, evaluate in the sandbox, and gate it.
4. Persist the updated `optimization/STATE.md` and append hypothesis, diff, trial delta and verdict to `optimization/ledger.jsonl`.
5. Emit quiet outcome-only reports only on verified promotions, phase transitions, or unrecoverable blockers. No progress streams and no raw logs.

After convergence, shift from the active hillclimb cadence to low-frequency regression-watch and real-session trace harvesting without wasting idle runs.

## Operating entry points

- `/optimize` (`commands/optimize.md`): concise operator/router procedure for one safe cycle.
- `skills/self-optimization/SKILL.md`: reusable, cross-platform procedure for any future model or workflow.

## Related documents

- [development.md](development.md) - board tests, worktree workflow, scripts and multi-OS notes.
- [architecture.md](architecture.md) - host, config tree, agents, board, worktrees and plugins.
- [agents.md](agents.md) - agent roles, permissions and the header / attach protocol.
- [board.md](board.md) - board tools, tasks, gates, verdicts, merge and per-root state.
- [swarm.md](swarm.md) - dispatch protocol end to end.
- [memory.md](memory.md) - memo single-writer, skills, memories and tools.
- [configuration.md](configuration.md) - config fields, MCP servers, permissions and cross-platform notes.
- `optimization/MISSION.md`, `optimization/STATE.md`, `optimization/audit/step0-coverage.md` - campaign control files.
