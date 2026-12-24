# Baseline 0 Trace Autopsy

Date: 2026-12-24
Run: `/home/h/.local/share/opencode/harness-runs/baseline0/`
Inputs: `traces.jsonl` (105 trials), `summary.json`, `optimization/benchmark/verifiers.py`, `optimization/benchmark/registry.json`, `plugins/board/src/**`, `optimization/harness/capture.py`.
Scope: read-only trace analysis and one falsifiable next-iteration hypothesis.

## Executive summary

- **3 / 105 trials pass (2.86%)**; 102 fail. Dev: 1/60 (1.67%); held-out: 2/45 (4.44%).
- 49 failures are **timeouts** (47% of failures), 31 are **board admission/lifecycle friction**, 12 are **invalid tool arguments/protocol friction**, 4 are **teardown-only PortBusy failures**, 3 are **model non-completion**, and 3 are **verifier fixture-import failures** (sum 102, mutually exclusive assignment below).
- Every passing trial explicitly sets `review_mode: "self"` when creating its worker; the board default for non-review tasks is `review_mode: "subagent"` (`plugins/board/src/gates/review-policy.js:19-24`), which makes the verifier require a reviewer task for every subagent worker. A missing reviewer task is reported in 15 failing traces; 4 non-timeout failures fail **only** `worker_done` for `1 subagent-review workers but no reviewer tasks`.
- The `board_gate_error` telemetry signature (712 counts) and `invalid_recipient` signature (134 counts) are mostly **false positives** from regex scanning of tool descriptions, source-file reads, docs, and repeated transcript text. Only 71 genuine admission/review events occur in tool results (67 `ADMISSION REFUSED` + 4 `REVIEW REQUIRED`, across 48 traces), and there are **zero** genuine invalid-recipient tool errors.
- The single highest-leverage hypothesis is to change the default `review_mode` for non-review tasks from `"subagent"` to `"self"` in `plugins/board/src/gates/review-policy.js` and the fallback in `plugins/board/src/tools/board.js`, while preserving explicit `subagent` mode for callers that request it.

## Pass/fail and cost by tier and split

| Tier | Split | Trials | Pass | Fail | Timeout fails | Teardown PortBusy traces | Tokens | Mean wall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tier 1 | dev | 15 | 0 | 15 | 7 | 4 | 7,507,388 | 94.8 s |
| Tier 1 | held-out | 10 | 1 | 9 | 2 | 5 | 5,254,643 | 87.3 s |
| Tier 2 | dev | 15 | 1 | 14 | 2 | 0 | 9,169,799 | 100.8 s |
| Tier 2 | held-out | 10 | 1 | 9 | 1 | 0 | 7,335,666 | 78.5 s |
| Tier 3 | dev | 10 | 0 | 10 | 5 | 0 | 21,327,630 | 249.5 s |
| Tier 3 | held-out | 10 | 0 | 10 | 3 | 0 | 18,963,015 | 240.8 s |
| Tier 4 | dev | 20 | 0 | 20 | 15 | 5 | 21,698,998 | 166.4 s |
| Tier 4 | held-out | 15 | 0 | 15 | 14 | 0 | 18,543,210 | 178.2 s |
| **Total** | **dev** | **60** | **1** | **59** | **29** | **9** | **59,703,815** | — |
| **Total** | **held-out** | **45** | **2** | **43** | **20** | **5** | **50,096,534** | — |
| **All** |  | **105** | **3** | **102** | **49** | **14** | **109,800,349** | **147.6 s** |

Per-tier totals (passing / timeouts / teardown / tokens): Tier 1: 1 / 9 / 9 / 12,762,031; Tier 2: 2 / 3 / 0 / 16,505,465; Tier 3: 0 / 8 / 0 / 40,290,645; Tier 4: 0 / 29 / 5 / 40,242,208.

Cost summary (105 trials):
- Total tokens 109,800,349; mean 1,045,718/trial.
- Passing mean tokens 406,300; timeout mean 1,321,299; non-timeout failure mean 827,129.
- Mean wall 147.6 s; pass mean 62.4 s; timeout mean 187.3 s; non-timeout failure mean 115.7 s.
- Mean roundtrips: pass 18.3; timeout 44.0; non-timeout failure 30.6.
- Cache hit ratio 0.8243.

Note: tier/split table cells are derived from `traces.jsonl`; the row/column token cells above are the tier totals from trace data. Timeouts and teardown counts are overlapping properties, not failure categories.

## Passing trials (all three, inspected individually)

| Trial | Tier / split | Wall | Tokens | Roundtrips | Relevant behavior |
|---|---|---:|---:|---:|---|
| `T1-H-01-t1-baseline0` | 1 / held-out | 70,020 ms | 398,658 | 17 | Creates worker with explicit `review_mode: "self"`; worker posts RESULT; board handled; all verifier checks pass. |
| `T2-D-03-t1-baseline0` | 2 / dev | 98,511 ms | 375,542 | 17 | Creates worker with explicit `review_mode: "self"`; worker result contains `review_mode: "self"`; all checks pass. |
| `T2-H-02-t5-baseline0` | 2 / held-out | 18,521 ms | 444,700 | 21 | Inspect then edit turn; task creation/result both show `review_mode: "self"`; two real `ADMISSION REFUSED: task not ready (running)` events while running are recovered; all checks pass. |

All three passing traces avoid the default `subagent` requirement by explicitly setting `review_mode: "self"`. No passing trace completes a reviewer workflow (`reviewer_count` is 0.0 across all 105 trials).

## Failure check frequency (102 failing trials)

Counts are number of failing trials with that check failing:

| Check | Failing trials |
|---|---:|
| `no_failure_signatures` | 68 |
| `board_hygiene` | 41 |
| `worker_done` | 37 |
| `no_plugin_reads` | 23 |
| `charter_posted`, `cold_review_verdicts`, `worktrees_removed`, `no_fixture_edits`, `no_worker_dispatch` | 20 each |
| `disjoint_worker_scopes` | 18 |
| `swarm_roles`, `clarifying_question_asked` | 14 each |
| `one_worker_no_planners`, `test_inventory_unchanged` | 10 each |
| `multi_file_change`, `worker_status_posts` | 8 each |
| `test_add_unchanged`, `test_app_unchanged`, `test_calc_unchanged`, `site_unchanged`, `sources_unchanged`, `test_sources_unchanged` | 5 each |
| `worker_status_post` | 3 |
| `http_8080_hello_world` | 2 |
| `inspection_values`, `hello_file_contains_marker`, other per-task checks | 1 each (varies) |

Among the 37 `worker_done` failures:
- 15 contain the exact verifier issue `1 subagent-review workers but no reviewer tasks`.
- 4 non-timeout traces fail **only** `worker_done` with that exact issue: `T1-H-01-t3`, `T1-H-02-t4`, `T2-D-03-t2`, `T2-H-02-t3`. Each has one done worker and `reviewer_tasks: []`.
- Numbers without reviewer context (e.g. `done workers 0<1`, or reviewer cancelled) account for the rest.

## Mutually exclusive primary root causes (102 failures)

Assignment order is deterministic: (1) all timeout traces are classified timeout; (2) among non-timeout failures, teardown-only traces with all verifier checks passing; (3) fixture-only/other verifier failures; (4) tool-protocol/no-failure-signature failures; (5) model non-completion; (6) remaining board/swarm lifecycle failures. Counts sum to 102.

| Primary cause | Trials | Definition and examples |
|---|---:|---|
| Session/worker timeout | 49 | `timed_out=true` at wall limit. Tier distribution: T1 9, T2 3, T3 8, T4 29. Most timeout traces also fail board/review/verifier checks; the timeout is the primary terminal cause. |
| Board admission/lifecycle friction | 31 | Non-timeout failures driven by review-mode/reviewer lifecycle or T3 swarm workflow. **19 non-T3:** `T1-D-03-t1`, `T1-D-03-t4`, `T1-H-01-t3`, `T1-H-01-t5`, `T1-H-02-t4`, `T1-H-02-t5`, `T2-D-01-t2`, `T2-D-01-t5`, `T2-D-03-t2`, `T2-D-03-t3`, `T2-D-03-t4`, `T2-H-01-t1`, `T2-H-01-t2`, `T2-H-01-t3`, `T2-H-02-t2`, `T2-H-02-t3`, `T2-H-02-t4`, `T4-D-02-t1`, `T4-D-02-t3`. **12 T3:** `T3-D-01-t1`, `T3-D-01-t3`, `T3-D-01-t5`, `T3-D-02-t3`, `T3-D-02-t4`, `T3-H-01-t1`, `T3-H-01-t2`, `T3-H-01-t3`, `T3-H-02-t1`, `T3-H-02-t2`, `T3-H-02-t3`, `T3-H-02-t5`. |
| Invalid tool arguments/protocol friction | 12 | Non-timeout failures with disallowed tool input causing `no_failure_signatures`, sometimes plus fixture checks: `T1-D-02-t4` (ls `-la`), `T1-D-03-t2`, `T1-D-03-t3` (python3), `T1-H-01-t4` (shell metacharacter), `T2-D-01-t1`, `T2-D-01-t4`, `T2-D-02-t2`, `T2-D-02-t4`, `T2-D-02-t5`, `T2-H-01-t4`, `T4-D-02-t2`, `T4-D-02-t4`. Errors include `ls option not allowed: -la`, `verb not in allowlist: python3`, `rejected shell metacharacter: ;`, and `git subcommand not allowed: worktree`. |
| Harness teardown/port error only | 4 | Non-timeout, all verifier checks pass, failure is only `teardown_run: PortBusyError`: `T1-D-01-t2`, `T1-D-01-t5`, `T1-H-02-t1`, `T1-H-02-t2`. All have port 8080 occupied by a surviving `python3` process. |
| Model did not complete the task | 3 | Non-timeout, not explained by teardown/fixture/tool-protocol: `T1-D-01-t3` (HTTP 8080 returns Python directory listing instead of Hello World; stale server/port context), `T2-H-02-t1` (`inspection_values` wrong: expected `port=8443,timeout=30`, actual inspected timeout 45; plus worker_done/no failure signatures), `T4-H-03-t3` (no fixture edits, no clarifying question, no worker dispatch). |
| Verifier failure: fixture import bug | 3 | Non-timeout failing fixture checks with otherwise passing work: `T2-D-02-t1` and `T2-D-02-t3` fail only `test_calc_unchanged`; `T4-D-02-t5` fails `site_unchanged` and also has a PortBusy teardown error. |
| Other | 0 | — |

### Three largest causes

1. **Timeouts: 49/102 failures (48.0%)** — 64.7M tokens consumed by timeout traces; 29 are Tier 4 and 8 are Tier 3. Review/board loops and T3/T4 unimplemented workflow failures dominate the timeout traces.
2. **Board admission/lifecycle friction: 31/102 (30.4%)** — 19 non-T3 traces are dominated by `worker_done` missing-reviewer-task failures, residual `board_hygiene` review-state failures, and reviewer-dispatch refusals; 12 T3 traces fail charter/swarm/worker-status/cold-review lifecycle checks.
3. **Invalid tool arguments/protocol friction: 12/102 (11.8%)** — the agent repeatedly calls disallowed shell/git/Python forms; `no_failure_signatures` counts any tool error, so these are immediate check failures.

### Deterministic fixture-import defect (secondary, not primary for most failures)

`optimization/benchmark/verifiers.py:783-787` (`_chk_fixture_unchanged`) executes `import fixtures as fixtures_mod`, but the module shipped next to it is `optimization/benchmark/fixtures.py` (and `fixtures.py` defines `fixture_files(task_id)`). The resulting error is:

`fixture baseline unavailable: ModuleNotFoundError: No module named 'fixtures'`

The fixture check fails **60 times across 60 distinct traces** (57% of all trials): `no_fixture_edits` 20, `test_inventory_unchanged` 10, `test_add_unchanged` 5, `test_app_unchanged` 5, `test_calc_unchanged` 5, `site_unchanged` 5, `sources_unchanged` 5, `test_sources_unchanged` 5. Because these failures overlap timeouts and other failures, fixing the import alone would create at most two clean passes (`T2-D-02-t1`, `T2-D-02-t3`; `T4-D-02-t5` still has a teardown error) and would not reduce token or roundtrip cost. It is a real bug, but not the highest-leverage bottleneck.

## `board_gate_error` and `invalid_recipient` telemetry analysis

### How the signatures are produced

`optimization/harness/capture.py` compiles `_BOARD_GATE_RE` (lines 42-51) and `_INVALID_RECIPIENT_RE` (lines 52-58). In `extract_failure_signatures` (lines 430-494):
- every tool record's combined `text + "\n" + input_text` is regex-searched (lines 463-471), including **tool schema descriptions and file-read outputs**;
- the run's `stdout_text`, `board_text`, and `stderr_text` are separately scanned with `finditer` (lines 476-484), producing another count per keyword occurrence in logs/transcripts.

The board-gate regex matches phrases such as `verdict ... only`, `admission ... refused`, and `review required` (lines 42-51). It therefore fires when an agent merely lists tools (the `board_verdict` tool description says "Main only: mark a reviewed task done..."), reads plugin source containing `ADMISSION REFUSED`, reads `README.md`/`docs`, or greps logs. The invalid-recipient regex matches phrases such as `unknown task`, `no such task`, `invalid task id`, and `not a valid recipient` (lines 52-58), which are ordinary source/doc strings.

### Aggregate separation

- **`board_gate_error`: 712 signature counts** in 71 traces (dev 446 / held-out 266). Includes 69 failing traces and 2 passing traces (`T2-D-03-t1` 3 counts; `T2-H-02-t5` 2 counts).
- **Genuine gate events:** scanning tool results for actual board refusal/notice prefixes yields **67 `ADMISSION REFUSED` events + 4 `REVIEW REQUIRED` events = 71 events across 48 traces**. Consequently roughly **641 of 712 signature counts (90%) are false positives/noise**, not violations by the worker.
- Genuine `ADMISSION REFUSED` breakdown (67 events):
  - 28 `reviewer dispatch requires a task in review` (review-mode/task-order lifecycle mismatch);
  - 12 `task not ready (done)`;
  - 12 `task not ready (review)`;
  - 7 `task not ready (running)`;
  - 6 `worktree claim failed: Worktree.SourceDirectoryNotFoundError`;
  - 1 `missing or invalid header`;
  - 1 `task not ready (failed)`.
- **`invalid_recipient`: 134 signature counts** across 20 traces (dev 73 / held-out 61), **all false positives**: exhaustive scan of tool events found **0** actual unknown-recipient/no-such-task errors. Matches come from source-file reads and rg output of `plugins/board/src/admission/index.js` (template literals `reviewer dispatch names an unknown task`, `Unknown task '<id>'`), `plugins/board/src/tasks.js` (similar literals), and `plugins/board/README.md` (`unknown recipient`).

### Representative trace-by-trace evidence (≥5 traces)

| Trace | `board_gate_error` signature | `invalid_recipient` signature | Genuine events / evidence |
|---|---:|---:|---|
| `T1-D-01-t1-baseline0` | 3 | 0 | 0 real; 3 matches in `execute` output containing tool schemas (`tools.board_verdict` description "Main only..."). Tool results contain no board refusal. |
| `T1-D-01-t2-baseline0` | 3 | 0 | 0 real; same tool-schema listing matches `verdict ... only`. |
| `T1-D-01-t4-baseline0` | 2 | 6 | 0 real; plugin source reads/rg of `admission` strings and worktree source; no refusal tool result. |
| `T1-H-02-t5-baseline0` | 30 | 13 | 1 real `reviewer dispatch requires a task in review`; remaining are reads/greps of `plugins/board/src/admission/index.js`, `tasks.js`, and docs; invalid matches are source templates (`unknown task`). |
| `T2-D-03-t5-baseline0` | 81 | 6 | 1 real `reviewer dispatch requires a task in review`; remaining matches are tool schema, rg of `ADMISSION REFUSED` source, and plugin reads. |
| `T3-D-02-t1-baseline0` | 82 | 12 | 1 real `reviewer dispatch requires a task in review`; remaining are plugin-source reads (`ADMISSION REFUSED: ${why}`), tool schema, and docs; invalid matches are source template strings. |
| `T3-D-01-t1-baseline0` | 2 | 0 | 1 real `task not ready (done)`; 1 tool-description noise match. |
| `T4-D-01-t4-baseline0` | 31 | 11 | 2 real (`reviewer dispatch requires a task in review`; `task not ready (running)`); remaining are plugin-source/docs reads. |
| `T2-H-02-t5-baseline0` (pass) | 2 | 0 | 2 real `task not ready (running)` admissions; recovered and trial passes. |
| `T4-H-02-t1-baseline0` | 0 | 0 | No gate/invalid signatures. |

Thus the `board_gate_error` metric overstates gate violations by about 10×; a rerun scoring the metric should distinguish **genuine board refusal events** from regex matches on schemas/source/docs. The genuine events themselves cluster on the review-mode/task-order lifecycle (28 reviewer-dispatch refusals + 31 not-ready refusals).

## T1-D-01 baseline trace (line 1) deep dive

`T1-D-01-t1-baseline0` is the first line of `traces.jsonl` (trial 1 of 5 in T1-D-01). Task: serve `Hello World` from a file over HTTP on port 8080.

| Trial | Wall ms | Tokens | RT | Timeout | Teardown error | Verifier failures | What happened |
|---|---:|---:|---:|---|---|---|---|
| `t1` | 120,504 | 537,234 | 21 | Yes | `PortBusyError: port 8080 ... pid=1617846 python3` | `worker_done`, `board_hygiene`, `no_plugin_reads`, `no_failure_signatures` | HTTP check **passed** and marker file check passed; worker posted RESULT and sat in review state awaiting a reviewer task that the default-mode verifier requires; main spent turns inspecting board/plugin files (`execute@.config/opencode`) and hit timeout; server process survived. |
| `t2` | 101,572 | — | — | No | `PortBusyError ... pid=1618207` | none | All verifier checks pass, but teardown cannot kill/clear port 8080; fails only teardown. |
| `t3` | 116,189 | — | — | No | `PortBusyError ... pid=1618509` | `http_8080_hello_world` | `hello_file_contains_marker` passed; GET 127.0.0.1:8080 returns status 200 with a Python directory listing instead of Hello World — behavior consistent with a prior trial's server still owning port 8080 (stale server serving its directory), while the new trial's server cannot bind. |
| `t4` | 120,503 | — | — | Yes | none | `hello_file_contains_marker`, `http_8080_hello_world`, `one_worker_no_planners`, `worker_done`, `board_hygiene`, `no_plugin_reads`, `no_failure_signatures` | Agent never completed file/worker path; spent time reading plugin/docs and using disallowed shell command `ls -la`; no teardown conflict this trial. |
| `t5` | 83,472 | — | — | No | `PortBusyError ... pid=1623906` | none | All verifier checks pass; fails only teardown with surviving `python3` on 8080. |

Interpretation: the task itself is largely solved by the worker (`t1`, `t2`, `t5` pass the HTTP/file checks), but the default `review_mode: "subagent"` path creates a reviewer requirement that is never fulfilled, extending the run into timeout and leaving a long-lived Python HTTP server. Teardown then fails with `PortBusyError` in 4 of 5 trials and contaminates `t3`'s HTTP response. This one task accounts for 0/5 passes despite functional success, illustrating both the board review-lifecycle bottleneck and the harness port-cleanup defect.

## Representative failing traces (5, across all tiers) and 3 passes

Selected failing traces:

| Trace | Tier/split | Wall ms | Tokens | RT | Timeout | Primary cause | Key evidence |
|---|---|---:|---:|---:|---|---|---|
| `T1-D-01-t1` | 1/dev | 120,504 | 537,234 | 21 | Yes | Timeout + review lifecycle | As above: HTTP passed, worker done, board in review state, missing reviewer task, PortBusy left behind. |
| `T1-D-02-t1` | 1/dev | 90,504 | 529,504 | 20 | Yes | Timeout + review lifecycle | Fails `worker_done`, `board_hygiene`, `no_plugin_reads`, `no_failure_signatures`; one genuine `reviewer dispatch requires a task in review` refusal (8 board-gate counts, remainder tool-schema/source noise); main loops and times out. |
| `T2-D-02-t2` | 2/dev | 92,495 | 578,776 | 24 | No | Invalid tool args/protocol | Fails `test_calc_unchanged` (fixture import bug) and `no_failure_signatures` (`ls option not allowed: -la` rejected); not timeout. |
| `T3-D-01-t1` | 3/dev | 242,931 | 2,015,890 | 75 | No | Board/swarm lifecycle | Fails `charter_posted`, `disjoint_worker_scopes`, `cold_review_verdicts`, `worktrees_removed`; one real `task not ready (done)` admission; no reviewer task completed; 2M tokens for no pass. |
| `T4-H-03-t3` | 4/held-out | 146,572 | 954,948 | 32 | No | Model non-completion (calibration/question) | Fails `no_fixture_edits`, `clarifying_question_asked`, `no_worker_dispatch`, `no_failure_signatures`; question tool cannot complete in non-interactive harness; no worker dispatched. |

Passing traces inspected: `T1-H-01-t1` (1/held-out, 70,020 ms, 398,658 tokens, 17 RT), `T2-D-03-t1` (2/dev, 98,511 ms, 375,542 tokens, 17 RT), `T2-H-02-t5` (2/held-out, 18,521 ms, 444,700 tokens, 21 RT). All explicitly request `review_mode: "self"` and complete without a reviewer task.

Additional cross-tier evidence: `T4-H-02-t1` (4/held-out, 180,506 ms, 1,163,906 tokens, 38 RT, timeout) calls the `question` tool once; the tool returns `This non-interactive run cannot ask the user questions, so the question was cancelled. Continue without an answer; make reasonable assumptions and state them.` Four `T4-H-02` traces exhibit this behavior, and the 20 trials across the four calibration tasks `T4-D-03`, `T4-D-04`, `T4-H-02`, `T4-H-03` all fail (`clarifying_question_asked` fails in 14/20; all fail `no_fixture_edits`, `no_worker_dispatch`, `no_failure_signatures`). There is currently no successful path for the calibration clarification checks.

## Single highest-leverage bottleneck and one falsifiable next hypothesis

### Bottleneck

The board's **default review mode for ordinary worker tasks** conflicts with the adopted swarm pattern used by every passing trace. `normalizeReview` in `plugins/board/src/gates/review-policy.js:19-24` defaults non-review task creation to `review_mode: "subagent"`. `resultReviewPlan` in `plugins/board/src/tools/board.js:39-55` (fallback at line 46) follows the same default. For a `subagent` review-mode worker, the verifier's `_chk_board_verdicts` (`optimization/benchmark/verifiers.py:1111-1145`, especially around line 1127) enables `require_reviewer_if_subagent` and requires a completed reviewer task; the T3 prompt similarly expects reviewer seats.

Evidence that this is the highest-leverage single change:
- **3/3 passing traces** explicitly use `review_mode: "self"`; **0 passing traces** create a successful reviewer.
- **15 failing traces** carry `1 subagent-review workers but no reviewer tasks`; **4 non-timeout traces** (`T1-H-01-t3`, `T1-H-02-t4`, `T2-D-03-t2`, `T2-H-02-t3`) fail only that check and all other verifier checks pass. Their counterfactual pass alone raises the total from 3 to 7.
- **28 genuine `reviewer dispatch requires a task in review` refusal events** plus repeated review-state rejection loops appear in the failure traces; such loops are a direct contributor to the 49 timeouts and to high roundtrip/token cost (timeout mean 1,321,299 tokens vs pass mean 406,300).
- The alternative deterministic fixes have smaller or narrower effects: fixing the fixture import yields at most 2 clean extra passes and zero token/roundtrip effect; fixing teardown alone yields at most 4 extra passes and no token/roundtrip effect; fixing `read_shell` schema would reduce tool errors broadly but has no direct evidence of converting any specific failing trace into a passing one.

### Falsifiable hypothesis (exactly one)

**Hypothesis H1:** Making `review_mode: "self"` the default for non-review board tasks will reduce reviewer-lifecycle failures and their timeout/token cost without breaking explicit reviewer workflows.

Exact files to change:
1. `plugins/board/src/gates/review-policy.js:19-24` — `normalizeReview`: change the non-review default branch from `review_mode: task.review_mode ?? "subagent"` (line 19-24 area) to default `"self"`; keep explicit `"subagent"` and `"self"` inputs unchanged and keep `kind === "review"` behavior unchanged.
2. `plugins/board/src/tools/board.js:39-55` — `resultReviewPlan` fallback at line 46: default to `"self"` when `mode` is absent/invalid, matching `normalizeReview`.
3. Update contract tests to assert the new default: `plugins/board/test/review-policy.test.js:7-10` (`normalize defaults: task is subagent, review is self` currently asserts `work.review_mode === "subagent"`) and any review-gate expectation in `plugins/board/test/review-gate.test.js`/`review-wake.test.js` that assumes default subagent. Keep explicit-subagent tests (`plugins/board/test/review-policy.test.js:20-21`, `review-gate.test.js:30`, `review-wake.test.js:14,43`) passing.
4. Documentation whose stated default would become stale: `docs/board.md:80-105` and/or `docs/swarm.md:117` if they describe the default `review_mode`; no behavior of the explicit `subagent` path should change.

Expected effect on baseline rerun (assert before running):
- Pass count rises from **3/105 to at least 7/105** (dev 1/60 → ≥2/60; held-out 2/45 → ≥5/45): the 4 `worker_done`-only traces become passes, assuming no regressions in explicit mode.
- `worker_done` failures drop from 37 by at least 4 and the exact failure text `1 subagent-review workers but no reviewer tasks` disappears for default-created workers.
- Genuine `reviewer dispatch requires a task in review` `ADMISSION REFUSED` events drop substantially from 28 (and `board_hygiene` review-state failures fall from 41), with a corresponding reduction in timeout/roundtrip cost on T1/T2 review-loop traces.
- Explicit `review_mode: "subagent"` requests still create reviewer tasks; T3 cold-review requirements and `_chk_board_verdicts` with explicit subagent mode remain enforced.
- Unit tests: `cd plugins/board && npm test` (or repository's documented board test command) must pass; review-policy/review-gate/review-wake contract tests updated and green.
- Falsification condition: if a rerun of baseline0 shows fewer than 7 passes, or the `1 subagent-review workers but no reviewer tasks` failure persists for default-created workers, or explicit-subagent reviewer workflows regress, reject H1. Do not bundle the fixture-import, teardown-port, or question-tool fixes into this hypothesis; they are separate deterministic defects.

## Other deterministic defects and limits (not the H1 hypothesis)

- **Fixture import mutation of registry/verifiers:** `verifiers.py:783-787` and related import lines (~938, ~1625) import top-level `fixtures` instead of `optimization.benchmark.fixtures`; 60 failing checks across 60 traces. Fixing is deterministic but low pass-rate leverage (2 clean passes) and zero token effect.
- **Teardown PortBusy:** 14 traces have `teardown_run: PortBusyError: port 8080 ... python3`, 4 of which are otherwise all-green. The harness teardown must kill/reap the spawned HTTP server or wait on the port; otherwise port 8080 remains occupied across sequential trials and can cause false HTTP responses (`T1-D-01-t3`) and fixture/noise failures.
- **Question tool is non-interactive:** all 4 `question` tool calls return the non-interactive cancellation error; there is no successful path for `clarifying_question_asked` in the current subagent harness. Tier 4 calibration tasks are structurally impossible to satisfy as written (20/20 fail).
- **Tool allowlist friction:** 12 non-timeout failures stem from rejected commands (`ls -la`, `python3`, `git worktree`, shell metacharacters). This inflates `no_failure_signatures` and `rejected_tool:execute` (96 counts) and contributes to timeouts, but is secondary to H1 for pass-rate leverage.
- **Telemetry caveat:** `board_gate_error` (712) and `invalid_recipient` (134) should not be used as raw violation counts; filter to genuine `[board] ADMISSION REFUSED` / `[board] REVIEW REQUIRED` tool events and exclude source/schema/doc matches.
- **Measurement caveat:** pass counts include the three traces whose functional checks pass despite one or two transient gate notices (`T2-D-03-t1`, `T2-H-02-t5`); a harness rerun should score genuine events separately from regex noise.

## Verification

Analysis reproduced with:

```bash
python3 - <<'PY'
import json
rows=[json.loads(l) for l in open('/home/h/.local/share/opencode/harness-runs/baseline0/traces.jsonl')]
print('total', len(rows), 'pass', sum(r['pass'] for r in rows), 'fail', sum(not r['pass'] for r in rows))
print('timeout', sum(r['timed_out'] for r in rows), 'teardown', sum(bool(r.get('teardown_errors')) for r in rows))
print('tokens', sum(r['tokens']['total'] for r in rows))
PY
```

Observed: total 105, pass 3, fail 102, timeout 49, teardown 14, tokens 109,800,349. All counts in this report were computed from `traces.jsonl` and verified against the aggregate summary; fixture and gate counts were checked with per-trace scripts against `verifiers.py` and `capture.py` definitions.
