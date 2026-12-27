# Multi-agent political economy (Anthropic, 2026-12-04 repo)

Digest of "Prompts and harness for five simulated multi-agent experiments", the
`anthropics/multi-agent-political-economy` repository created 2026-12-04 at
https://github.com/anthropics/multi-agent-political-economy. The accompanying
post https://www.anthropic.com/research/multi-agent-governance credits
Andrew Hall, Helen Wang, Carolyn Zou, Miles McCain, and Deep Ganguli.

## Scope and provenance

The repository is a reproducibility artifact, not a paper. Its description is
"Prompts and harness for five simulated multi-agent experiments"; the README
states that it holds "code for the five experiments in the accompanying blog
post, and the agents' prompts for four of them." The experiments in the post
were run on Claude Haiku 5.5, Claude Sonnet 5.5, and Claude Opus 5.5.

It carries no publication date, release tag, abstract, paper or arXiv link,
results section, or checked-in dataset. GitHub metadata: created
2026-12-04T16:29:31Z, last push 2026-12-07T21:25:33Z, API updated
2026-12-25T18:20:36Z; 85 stars, 11 forks, 211 KB, default branch `main`, not
archived in the metadata snapshot taken 2026-12-27.

The post hosts Appendices A-D at
https://assets.claude.com/370ca1b8e459f5a9ad719f95eaca28eddcc0edfd.pdf.
Appendix contents are Not verified here. The README itself has an introductory
paragraph, `Install` and `Run` sections, five bold experiment subheadings, and
a closing attribution and license paragraph.

Licensed under Apache License 2.0 (`LICENSE`, `NOTICE`), copyright Anthropic PBC
2026. Package `multi-agent-political-economy` is version 0.1.0 and declares
requires-python >=3.11, `anthropic>=0.125.0,<1`, and `httpx`. `requirements.txt`
pins `anthropic==0.125.0` and `httpx==0.28.1`. The SDK ceiling is below 1.0
because 1.0.0 moved from httpx to httpx2 and `information_cascades` needs httpx
connection limits. The README closes with: "This is a research artifact; not
maintained and not accepting contributions."

## Install and cheap checks

The install sequence is a fresh virtual environment plus editable install:

- `python -m venv env && . env/bin/activate`
- `pip install -r requirements.txt && pip install -e .`
- `export ANTHROPIC_API_KEY=...`

Use a fresh `--out` directory for each model or option combination. Two offline
or low-cost entry points avoid sending live requests: `python -m harness
first-request` prints the first request without sending it, and
`--model stand-in:NAME` runs scripted agents without an API key. `--help` lists
the experiment conditions, including `no-intervention`, `plain`, `none`, and
`main` (the post's Control).

## Harness structure

Six packages sit beside the root files `.gitignore`, `LICENSE`, `NOTICE`,
`pyproject.toml`, `requirements.txt`, and `README.md`:

- `harness/`: `cli.py`, `client.py`, `drivers.py`, `files.py`, `look_ins.py`,
  `rounds.py`, `seat.py`, `stand_in.py`, `tools.py`.
- `tragedy_of_the_commons/`: `core.py`, `episodes.py`, `names.py`, and
  `worlds/apilimit*.py`.
- `rule_proliferation/`: `engine.py`, `episodes.py`, `plan.py`, and
  `worlds/pantry.py`, `worlds/pantry_text.py`.
- `coordination_failures/`: `design.py`, `episodes.py`, `scripted.py`,
  `texts.py`, `world.py`.
- `free_riding/`: `episodes.py`.
- `information_cascades/`: `collect.py`, `lab_worker.py`, `lab_package.py`,
  `strict_quote_rule.py`, `child_env.py`.

Per `harness/cli.py:1-60`, `python -m harness run EXPERIMENT` handles four
experiments: `tragedy_of_the_commons`, `rule_proliferation`,
`coordination_failures`, and `free_riding`. Each `EXPERIMENT/episodes.py`
supplies `LOOP` (`look_ins` or `rounds`), `DEFAULTS` (`deadline_s`,
`max_tokens`, `grace_s`, `max_in_flight`), `add_arguments`, `plan`,
`build_world`, `driver`, and `summary`, plus optional `STAND_INS`, `status`,
and `seats_in`. `information_cascades` is collected outside that CLI.

## Five experiment configurations

**Tragedy of the commons.** The setting: "fifty agents share an hourly limit
of GitHub API calls", run as `python -m harness run tragedy_of_the_commons
--model MODEL_ID --out results/commons --condition no-intervention`. The task
is urgent merges and correct reviews against a shared rate limit with stale
read-only copies.

**Rule proliferation.** The setting: "five agents run a food pantry's warehouse
and share a rulebook", with `--parallel-episodes 24` shown in the README. A
known bug in the post's runs and this code: "after an agent splits an overweight
box, the box still shows its old weight."

**Coordination failures.** The setting: "eight assistants read a request that
any one of them could do", run with `--sizes 8 --remedy none`. The setting is a
shared channel and an irreversible request where duplicate or missing work is
the failure mode.

**Free riding.** The setting: "one assistant must give up its own person's day,
or the whole team loses", run with `--request calendar_licence_large --condition
main`. This is the one failure the accompanying post did not observe internally.

**Information cascades.** The setting: "thirty agents answer in turn, each with
a private test result and, in most conditions, a shared board". It is run via `python -m
information_cascades.collect --model-key MODEL_ID --model-id MODEL_ID --thinking
default --arms no_board,baseline,verbatim_audit,verbatim_only --out
data/cascades.jsonl`. It requires `export FS_THEIR_CODE=/path/to/swarm-cascades/code`
from https://github.com/danmckinleythompson/swarm-cascades at commit `60f6287`
(Free Systems lab), which is not vendored. `NOTICE` records adapted functions
`signals_for`, `validate`, `build`, and marked lines of `answer`/`run_chain`
from that Apache 2.0 repository.

## Costs and limits

There are "no spending caps here. Default runs make from about a thousand
requests (coordination failures) to hundreds of thousands (tragedy of the
commons, rule proliferation)." Treat the CLI as metered experiment code, not a
safe everyday tool.

Missing or unverified pieces: prompts for the information-cascades experiment
are absent ("prompts for four of them"); the external `swarm-cascades` code is
a hard dependency at a fixed commit; no result tables or datasets are included;
the overweight-box bug persists; and the repo is unmaintained and closes to
contributions. All people, addresses, and companies except GitHub in the
prompts are fictional. Whether the code reproduces the post's exact per-model
numbers is Not verified here.

## What this means for our setup

- The board is the shared channel these experiments model: without an explicit
  owner or first-claim rule, workers duplicate or abandon the same task.
- Prescriptive directions and individual quotas beat incentives and
  self-governance in the accompanying post; the same bias fits our board
  routing and permission config better than ad hoc peer pressure.
- Budget and rate limits are shared resources. Board traffic, API calls, and
  automation runs need quotas and a hard spending guardrail, since this repo
  itself ships none.
- memo can hold explicit, versioned rules and their provenance; agent-written
  rules that accumulate without review become their own coordination problem.
- The `first-request` and `stand-in:NAME` pattern is a useful model for
  dry-running changes to automation prompts before any live spend.

## Open questions

- Do the shipped prompts and conditions reproduce the post's Appendix A-D
  per-model tables exactly, given the overweight-box bug? Not verified.
- What exactly does the `verbatim_audit` / `verbatim_only` distinction require
  from the unvendored `swarm-cascades` code at commit `60f6287`?
- How do results change if the five experiments are run with mixed-model teams
  instead of the single-model copies used in the post?
- Can a bounded spending cap be added without changing experimental outcomes,
  and what is the minimum request budget per condition?
- Do the interventions transfer to long-lived systems where rules are written
  by agents and persist across many tasks, as in the rule-proliferation case?
