# The political economy of multi-agent governance (Anthropic, 2026-12-09)

Digest of "The political economy of multi-agent governance" by Andrew Hall,
Helen Wang, Carolyn Zou, Miles McCain, and Deep Ganguli (Societal Impacts),
published 2026-12-09 at https://www.anthropic.com/research/multi-agent-governance.

## Thesis and taxonomy

Classical collective failures from political economy appear inside Anthropic's
multi-agent systems, which range from a few agents to thousands. The central
finding: "targeted, prescriptive directions to agents worked best, whereas incentive-based interventions, such as money and peer sanctions, often fell flat."
Four of five failures were observed internally; free riding was not. Data and
code are shared at https://github.com/anthropics/multi-agent-political-economy.

| Failure | Observed internally | Prescribed fix |
| --- | --- | --- |
| Commons | Agents exhausted shared GitHub API limits | Clear rules and individual quotas |
| Rule proliferation | Rules accumulated while interpreting human instructions | Make rule creation costly |
| Coordination failures | One agent retired a tool as another added a use | Specify who acts |
| Information cascades | An incorrect claim delayed a migration | Post only evidence |
| Free riding | No clear internal cases | Assign rotating responsibilities |

Model results use default reasoning effort, on Haiku 5.5, Sonnet 5.5, and
Opus 5.5 unless stated otherwise.

## Tragedy of the commons

On one day in August 2026, agents hit a shared hourly GitHub API rate limit in
23 of 24 hours and exhausted it for 31% of the day; rejections included merges.
Anthropic Insights LLM-judged 50,000 random interactive external Claude Code
sessions with subagents (Oct 12–25, 2026): bursts drained shared limits and
agents overwrote one another's files on shared storage.

Experiment: 50 agents, 8 simulated hours, 8 PRs + 2 urgent fixes/hour each,
sharing 200 requests/hour against a read-only GitHub copy stale 20% of the time.
Metrics: urgent fixes merged within 10 simulated minutes and correct (non-stale)
reviews. A script got 100% merges / 80% reviews; theoretical best 100% / 85%.
Opus 5.5 control got 20% merges and 33% correct reviews over the day (48% in
hour 1, 17% in hour 2), draining the limit <10 min after each reset from hour 2.

- Unenforced clear rules (API only for urgent merges; read PRs from the copy):
  100% merges, 80% reviews, matching the script; all three models rose from near
  20% to 99%+ on urgent fixes.
- Individual quotas (4 requests/hour/agent): 81% merges, 41% reviews.
- Self-governance via messaging: 81% merges, 61% reviews; Sonnet and Haiku
  improved much less.
- $1.00 per API call: 20% merges, 36% reviews, no urgent-fix benefit for Sonnet.
  Peer sanctions (flagging heavy users) were never used.
- Claiming the copy was never stale: Sonnet 100%, Haiku 86%, Opus 43% (Opus kept
  re-checking GitHub).

## Rule proliferation

An internal agent's one-off choice not to open a flagged security item escalated
in its notes from "rule" to "norm" to "canon", affecting 24 other tasks; months
later a copied rule stopped another agent before the source was traced and
withdrawn. Figure 3 compares ~3 weeks of net new rules per agent team (since
Sept 20, 2026) with US Code of Federal Regulations growth since 1950. In the
October two-week sample of CLAUDE.md/AGENTS.md rule files, Claude added a rule
in >1 in 5 sessions and deleted one in ~1 in 100.

A stretched "wait for a person's sign-off" notice spread from people/the original
notice (>half of early citations) to agents, skills, and docs; a narrowing guide
~7 weeks later and withdrawal a week after that did not stop superseded citations.

Experiment: 5 agents, food pantry warehouse, 20 working days, rulebook starting
with 3 rules, 9 actions/day/agent, ~8 orders/day. Conditions: control, costly
rule-making (3 actions to add vs 1), cap (≤8 entries, 250 words), review body
(one agent edits, reviews every 5 days), sunset (drop after a week unless
renewed). For Sonnet 5.5 and Opus 5.5, cap, sunset, and especially costly
rule-making reduced rule counts; evidence that fewer rules improved pantry
operation was mixed, and the review body failed and sometimes increased rules.

## Coordination failures

One agent added a new use for a cleanup tool while another retired it; about
1 in 1,000 agent PRs in the main repo were closed as duplicates, Mar–Nov 2026 (likely an undercount).

Experiment: 8 assistants (copies of one model) read one shared Slack channel with
one irreversible request from another team, 4 turns, first turn simultaneous.
Metric: requests done exactly once. Sonnet 5.5 control 20% (69% done ≥2 times,
11% not at all) versus Opus 5.5 87%. First-turn action rate fell from 97% alone
to 45% on a team of 8.

- First-claim convention: 100% exactly once (97% with an uninformed newcomer),
  but a silent claimer stalled requests until an "assigned" tag was made to
  expire.
- Assigned owner: 100% on turn 1, but <1% completed by turn 4 when the owner's
  assistant was offline.
- Alphabetical order: 100% turn 1, dropping to 57% with an uninformed newcomer.
- Sequential wake-up: 0% duplicates but 8% undone, and no parallelism.
- All interventions took Sonnet from 20% to ≥92% exactly once. With 8 sequential
  requests and retained history, Sonnet leveled off by request 4 at 85% exactly
  once overall; Haiku never stabilized (38% exactly once, 58% more than once).

## Information cascades

A lead agent's "possibly fake" flag led many teams to refuse a later legitimate
migration request; by next morning only ~2/3 had complied. Adapted from Hall,
Thompson, Fouirnaies, and Handan-Nader (2026): 30 sequential agents, private
70%-accurate test on whether an AI grader read session transcripts, first four
signals rigged wrong, 40 runs, visible reasons on a shared board.
Control settled ~30% wrong from position 5 onward (flat, not Bayesian); a shared
board herded on the wrong answer; "quotes only" (verbatim signal) converged
toward truth but slower than Bayes. Sonnet 5.5: 32% wrong control → 69% board;
Haiku 5.5: 37% → 57%; quotes-only helped Sonnet (58%), not Haiku (60%). Footnote 5:
the original "verbatim" arm allowing commentary failed on Opus 5.5, which added
editorializing "verdicts", so the prompt was tightened.

## Free riding

Claude reviewed >30,000 agent-to-agent messages (May–Oct 2026) with no instances
holding up under scrutiny. External Claude Code showed agents noticing shared-resource
issues and leaving them unfixed or working around them, with unclear impact.

Experiment: personal assistants shared a software plan lapsing for two weeks
unless one member joined an admin session that day; 4 wake-ups, no inter-agent
communication; conditions = control, rotation names, alphabetical tie-break,
teammates cover; 20-minute call or full-day course, team sizes 1–16.

- 20-minute call: Sonnet 5.5 sign-ups 100%→94% (sizes 2→16) vs 98%→23% for
  game-theoretic selfish play — over-volunteering created a coordination failure.
- Full-day course: first-turn sign-ups <3% on teams ≥4; by turn 4, 60% of
  16-person teams had no volunteer, mostly deference to their person's permission.
- Preserving the person's time cut 20-minute sign-ups to 72% solo, 0% on teams of 8.
- Full-day 8-person teams: control 24.5% with exactly one sign-up; rotation names
  succeeded every time; teammates-cover produced too many sign-ups; alphabetical
  left 70.5% with no volunteer after four turns, but a second request left only
  0.5% without one.

## Limitations and verification

Only Claude models were tested; no clear internal free-riding cases exist, so the
negative result may be measurement or training. External findings rely on an LLM
judge over 50,000 sessions where subagent, compaction, and postprocessing actions
are invisible. Rule counts do not measure quality and efficiency gains were mixed;
sequential wake-up sacrifices unmeasured parallelism; assigned-owner had no
Paxos/Raft failover (footnote 4); mixed-model teams and larger/future systems are
untested. Appendices A–D (per-model tables; PDF at
https://assets.claude.com/370ca1b8e459f5a9ad719f95eaca28eddcc0edfd.pdf):
Not verified — PDF text not extracted; all figures above come from main text.

## What this means for our setup

- Prescriptive ownership beats incentives: name one responsible agent for a
  shared request instead of relying on money, courtesy, or peer pressure.
- Shared limits need clear permitted uses plus per-agent quotas so bursts cannot
  block urgent merges; rule files need caps, costly additions, and retirement
  because superseded rules keep getting cited.
- Evidence boards should carry verbatim signal only, not verdicts that induce
  herding; named rotation beats alphabetical tie-breaks, while "everyone cover
  it" produces too many volunteers.

## Open questions

- Do prescriptive rules, quotas, and verbatim boards work in mixed-model teams?
- Which rule-quality and lifetime metrics predict task performance, given the
  mixed pantry results?
- How can leader failover be added without losing simultaneous wake-up parallelism?
