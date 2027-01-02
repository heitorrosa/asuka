# Multi-server bridge (vision, seams, phases)

Status: design reference as of 2027-01-01. No implementation exists yet; this document records verified seams and open gaps. Spike evidence lives under `/tmp/opencode/` (ephemeral).

## 1. Goal and constraints

- **Multi-computer future**: one shared board/message stream across machines; dispatch a worktree or subagent on another computer.
- **User decision** (recorded): the target computer is declared on `board_task_create`, not at dispatch time.
- **Eventual topology**: a Python daemon `server.py` (shared board/messages, host registry, auth, dispatch registry, replay cursors) with a per-host `client.py` and an OpenCode plugin bridge connecting each host to it. Existing board plugins can be replaced by the bridge plugin later where practical.
- **No custom UI for now**. T3Code and Orca own their subagent architectures because they own their UIs; we will not build a UI. The goal is to replicate how OpenCode integrated Claude Agent: intercept and transmit events and tool calls via the `opencode2` API.
- **Implemented locally (P5 partial)**: native `opencode_session_create` / `opencode_session_prompt` / `subagent` are denied globally in `opencode.json` (`permissions` deny rules, resolved into every agent). `board_task_dispatch` still invokes `subagent.execute` by passing `agent: "board-dispatcher"` in its context, a hidden subagent that allows only `subagent`; direct use is forbidden by the conductor prompt and denied in worker/planner/reviewer/researcher roles. A `session_prompt` `computer=` field is still not implemented.

## 2. Reference systems (brief)

| System | Architecture | What it does | Why not copied |
|---|---|---|---|
| T3Code | Local app-owned subagent row | Polls remote thread; copies completion/question into local notices | Needs its own UI host |
| Orca | Remote server owns state, thin client, managed `orcad` server | Remote-owned state and managed server | Needs its own UI/client |

Neither mirrors a live stream; IDs are host-scoped. Not copied because we are not building a custom UI.

## 3. Verified OpenCode transport and auth

Version: `anomalyco/opencode@dev` v2.7.0, checked 2027-01-01. "Spike" = exercised in `/tmp/opencode/bridge-inject` or `/tmp/opencode/bridge-trigger`; "audit" = source audit only (not re-exercised here).

| Area | Fact | Evidence |
|---|---|---|
| Isolated server | `opencode serve --hostname 127.0.0.1 --port N` works. Isolation via `OPENCODE_CONFIG_DIR` / `OPENCODE_PASSWORD` or separate XDG dirs. Basic auth user `opencode` + password from serve output/service config. | spike (both dirs use isolated XDG + config) |
| In-plugin virtual fetch | `fetch("opencode:///api/...")` in a plugin uses an authenticated curated subset (e.g. `POST /api/session`, `/api/info`; `/api/session/:id/move` refused). | spike (manual test: `opencode:///api/info` and `POST /api/session` worked; `/api/session/:id/move` refused) |
| `session.create` | Accepts explicit `id` (idempotent: same id returns same session), `agent`, `parentID`, `title`, `model`. `location` ignored when `parentID` is set. Unknown `parentID` -> `404 SessionNotFoundError`. | spike for explicit id + parentID; audit for the rest |
| `session.move`, `session.wait`, `session.prompt` | Exist and work; `move` preserves id/parentID/messages and changes location. | spike (`move`, `prompt`); audit (`wait`) |
| `session.synthetic` | `type: "prompt"`-style request arrives as inbox user-role with `delivery: "steer"`; `resume:false` does not wake the agent; the model reads the synthetic text as a user message. | spike (`REPORT.md` §2) |
| `session.import` | New session IDs only; accepts settled messages only when `time.completed` is set; existing id -> `409 ConflictError`. | spike (`REPORT.md` §3) |
| `DELETE` session | Works (204). | spike |
| Running jobs | `GET /api/experimental/job` lists running jobs (`kind`, `childSessionID`, `status`, ...); empty after completion. | spike (`RESULT.md`, `result-job-*.json`) |
| Event stream | `/api/event` SSE is volatile: no replay, can drop. | audit |
| Per-session log | `GET /api/experimental/session/:id/log?after=<seq>&follow=true` is a replayable per-session cursor. | audit |
| Assistant/tool write | **No HTTP route writes assistant/tool parts into an existing session.** | spike + audit |

Source-audit items are from the researcher audit of `anomalyco/opencode@dev` v2.7.0 (fetch date 2027-01-01); they were not all re-run in these two spikes and are marked Open in §8 where unverified here.

## 4. Plugin host capabilities (verified vs v2.7.0, 2027-01-01)

Public `ctx` keys observed at runtime (`bridge-inject/REPORT.md` §1):

```
ctx: app, location, options, agent, aisdk, command, credential, event, experimental,
     generate, model, provider, integration, mcp, permission, plugin, reference, rpc,
     skill, storage, tool, vcs, websearch, worktree, session, shell
session: hook, list, create, get, remove, switchAgent, switchModel, prompt, generate,
         command, compact, synthetic, interrupt, update, move, wait, context, form, instructions
event: subscribe
experimental: terminal, generate, artifact, automation, push
```

- **No** message-part append, arbitrary bus event emit, `ctx` listener integration, or `SubagentJob` service exposure. `ctx.event` has only `subscribe`; `ctx.rpc` is register+emit. (`REPORT.md` §1, §4)
- **Hooks**: `prompt`, `experimental.step`, `fork`, `experimental.idle`, `context`, `title`, `retry`, `experimental.terminal`, `generate`, `artifact`, `automation`, `push`. The `prompt` hook can mutate the user prompt before queueing/persisting. The `experimental.step` hook can inject a durable synthetic message into an existing session (verified: `msg_2d33be360001c2OlKYfItJk7kV`); gate on `p.first`/existing messages to avoid duplicating every step. (`REPORT.md` §2)
- **Setup is lazy**: after server start, plugin setup runs on first location-booting request (e.g. `GET /api/agent`), not on `GET /api/session` alone.
- **Setup deadlock**: calling `ctx.session.prompt` inside plugin `setup` deadlocks activation (promise never resolves, later shutdown timeouts). Calling it from a timer/event handler after setup returns works. (`REPORT.md` §1)
- **External trigger**: verified via a plugin-owned Node `http` server opened inside lazy `setup` on `127.0.0.1:49394`, `POST /trigger`, with no model tool call needed. Alternative from audit: `ctx.rpc.register` + events.emit -> `POST /api/rpc/:rpcID/:method` (not spiked). (`bridge-trigger/RESULT.md`, `cfg/opencode/plugins/trigger/index.js`)
- **Built-in subagent invocation from a plugin**: `found = ctx.tool.list().find(name === "subagent")`; call `found.execute(input, { sessionID: anchorSessionID, progress: async fn })`. Minimal `{ sessionID }` fails with `TypeError: s.progress is not a function`; adding only `progress` passes. Verified child created under the anchor, a running `SubagentJob` in `/api/experimental/job` (`kind: subagent`), child replied `pong`, and the anchor received a synthetic `<background-result kind="subagent" state="completed">`. Anchor `ses_remoteanchor0000000000002`, child `ses_d2cb967c3ffeeYoNxOJgfdy5XI`. Direct `session.create` + `prompt` skips the `SubagentJob` and the background-result notice. (`bridge-trigger/RESULT.md`)

## 5. Stream-injection verdict matrix

| Goal | Available mechanism | Verdict | Evidence |
|---|---|---|---|
| Assistant/tool parts into an **existing** session | None via plugin/HTTP. `session.import` is new-id only; `synthetic` produces only `type: "synthetic"`; hooks inject only synthetic/user. | **Not possible** through current public API | `bridge-inject/REPORT.md` §2–§3, §5(a) |
| Progress / completion notices into an existing session | `ctx.session.synthetic` (`resume:false` inbox badge/no wake; `resume:true` runs) or `experimental.step` hook (durable synthetic). Rendered as synthetic; model sees it as a user message. | **Works** (as synthetic/user-role notices) | `REPORT.md` §2, synthetic `msg_2d33be360001c2OlKYfItJk7kV` |
| Duplicate local child with a remote ID | Explicit `session.create({ id })` works locally; same-id semantics across two servers untested; import also takes new ids. | **Possible locally, untested cross-server** | `REPORT.md` §2, §3; Open |
| Mirror a settled remote session | `session.import` with full `{info, messages}` for a new id; `export` gives the snapshot; imported session is promptable. Not appendable in place. | **Works for snapshot, not live** | `REPORT.md` §3, §5(c) |
| Exact live mirroring with **no custom UI** | No supported assistant/tool stream write and no plugin event emit. Needs an exposed message-part append, a custom reader/proxy, or an upstream/plugin API change. | **Not currently supported** | `REPORT.md` §1, §4, §5(a) |

**Bottom line**: the user's intercept/transmit ambition for live assistant/tool streams requires a seam beyond the current public API. Candidate seams to investigate: an exposed message-part append API; a custom reader/proxy that renders the remote stream outside OpenCode's message schema; plugin-side interception of subagent tool calls/events plus synthetic mirroring; an upstream patch. (`REPORT.md` §5, §7)

## 6. Proposed architecture

```mermaid
flowchart LR
  subgraph HostA["Host A (origin / caller)"]
    A1["Caller session + board"]
    A2["Bridge plugin"]
    A3["client.py"]
    A4["Local placeholder / shadow child<br/>(optional, same id)"]
    A1 --- A2
    A2 --- A3
    A3 --- A4
  end
  subgraph Server["server.py (future daemon)"]
    S1[("Shared board + messages")]
    S2[("Host registry + auth")]
    S3[("Dispatch registry + replay cursors")]
  end
  subgraph HostB["Host B (target)"]
    B1["OpenCode server"]
    B2["Bridge plugin / client.py"]
    B3["Anchor session (id = A parent session id)"]
    B4["Native subagent job child"]
    B1 --- B2
    B2 --- B3
    B3 --- B4
  end
  A3 <-->|"ws/http"| S1
  A3 <--> S3
  S2 <--> B2
  S3 <--> B2
```

- **Host A**: caller session + board, bridge plugin, `client.py`, and a local placeholder/shadow-child decision.
- **Host B**: OpenCode server with an **anchor session whose explicit id equals A's parent session id**, because `parentID` resolves locally on B; the dispatch runs as a native `SubagentJob` child under that anchor.
- **Local shadow child on A with a matching id**: open question (UI/stream presentation and id collisions).
- **Notices to A**: `session.synthetic` / `experimental.step` synthetic notices; arrival/departure/failure reported as notices until exact stream mirroring exists.
- **Failures/reconnect**: use the per-session log cursor (`?after=<seq>&follow=true`) for replay; synthetic idempotency via message id (reusing an id returns the original; reusing across session/kind -> 409).
- **Security**: localhost binding + auth, or Tailscale/SSH tunnel; never store secrets in docs or the repo.

## 7. Formal implementation phases

Local boundary facts (must be carried into P1–P3): board JSON files are **local per host**; locks, worktrees and the session-to-root bind map are local; pending queues live in memory. There is **no shared state yet** (`docs/board.md` §Persistence and locking; `plugins/board/src/scheduler.js`).

| Phase | Scope | Exit |
|---|---|---|
| **P0** | Decisions: computer declared on `board_task_create`; event/tool transmission via `opencode2` API; no custom UI; daemon + client + bridge shape | Decisions recorded (this doc §1) |
| **P1** | Local `board_task_dispatch` (single host) | Dispatch works locally on existing board boundaries |
| **P2** | Bridge plugin + `client.py` one-host-pair transport prototype (HTTP trigger, synthetic notices, native subagent job) | Verified local pair transport |
| **P3** | Cross-host dispatch + shared `server.py` state (host registry, dispatch registry, replay cursors) | Task created on host B via shared state; reconnect/replay |
| **P4** | Exact stream/tool-call interception | Blocked on a supported seam (§5) |
| **P5** | Block native `opencode_session_create` / `opencode_session_prompt`; add `session_prompt(computer=)` | Native create/prompt and `subagent` denied globally in live `opencode.json`; hidden `board-dispatcher` is the internal `board_task_dispatch` executor; `session_prompt(computer=)` not implemented |

## 8. Evidence ledger and open issues

Sources (all read 2027-01-01):

- `/tmp/opencode/bridge-inject/REPORT.md` — runtime plugin surface, session write attempts, import/export, events, option matrix (v2.7.0, server on `127.0.0.1:49395`).
- `/tmp/opencode/bridge-trigger/RESULT.md` + `result-*.json` — plugin HTTP trigger + fabricated ToolContext (server `127.0.0.1:49393`, plugin listener `127.0.0.1:49394`; task `t-mydit7w0-83c6`).
- `/tmp/opencode/spike-dispatch/result-a-*.json`, `result-b-*.json`, `cfg/opencode/plugins/spike/index.js` — tool-context dispatch routes (task `t-mydi598n-9915`; results dated 1798839384/1798839405).
- `/home/h/.config/opencode/docs/board.md`, `plugins/board/src/` — current local board state boundaries.
- Source audit of `anomalyco/opencode@dev` v2.7.0 (fetch date 2027-01-01) — transport/auth/job/log facts not re-spiked.
- `GET opencode:///api/agent` (live server, 2027-01-01): all five agents resolve `opencode_session_create` and `opencode_session_prompt` to deny; webfetch/websearch resolve to allow for all five agents (planner and worker carry no webfetch/websearch override; researcher allows them explicitly). After the hidden-dispatcher change and permission slimming, `opencode.json` denies `subagent` globally, visible agents carry only their effective overrides in frontmatter (Asuka denies shell/edit; planner denies shell/edit/`session_*`/`board_task_dispatch`; reviewer denies `external_directory`/shell/edit/`session_*`/`board_task_dispatch`; worker denies `session_*`/`board_task_dispatch` and allows shell/edit; researcher denies edit/`session_*`/`board_task_dispatch` and allows shell), and hidden `board-dispatcher` allows only `subagent` (the `board_task_dispatch` override). `board_task_dispatch` resolves to allow for Asuka from the global `*` allow and deny for the four visible specialist roles.
- `/tmp` is ephemeral: copy any evidence needed for later phases into a durable location.

### Open issues

- **Cross-host same-id placeholder**: whether a local shadow child can share an id with the remote child; untested across servers.
- **Replay semantics**: exact `log?after=&seq` cursor behaviour and dedupe under reconnect; audit-only so far.
- **Virtual fetch / RPC trigger**: `fetch("opencode:///api/...")` curated set and `ctx.rpc.register` -> `POST /api/rpc/:rpcID/:method` were not spiked.
- **Exact stream mirroring (P4)**: blocked until OpenCode exposes a message-part append seam or a custom reader/proxy is chosen.
- **Push / device notifications**: `ctx.experimental.push` shape was reverse-engineered; no device tested.
- **Board growth / multi-host locking**: no retention/compaction; current lock is per-host lease-based, not distributed consensus.
- **Security model for `server.py`**: auth mechanism and transport (localhost/Tailscale/SSH) not chosen.
