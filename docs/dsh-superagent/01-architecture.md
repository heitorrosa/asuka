# DeepSeek superagent prototype architecture

## Overview

dsh-superagent is a proactive coding agent for one GitHub repository, packaged as a bundle for DeepSeek Harness (`README.md:7`, `package.json:7`). It listens to GitHub and optionally Feishu, turns an allowed request into a work item, runs the work in its own agent session and directory, and answers in the original conversation, for example with a pull request (`README.md:7`). A web panel shows what needs a person (`package.json:34-43`, `src/app/http.ts:1`).

The repository is published as a research prototype, not an official DeepSeek product, and the README warns that it may contain bugs and inconsistent engineering practices (`README.md:3`). Its stated principle is to take as little human attention as possible while giving as much value as possible (`docs/000-philosophy.md:5`).

The domain is small and explicit: a Source produces Triggers, a Trigger belongs to Threads, an Eval decides a batch, an accept creates a Ticket with a Mandate, and an Assignment hands the Ticket to an Executor (`docs/001-domain.md:7`, `docs/001-domain.md:25-37`). Two agent roles exist, the main Session (`orchestrator` in code) and the Executor Session (`worker` in code) (`docs/001-domain.md:80-81`).

## Repository layout

The code splits into a domain core and an application layer. `src/core` holds the domain model and the Engine, and the application layer translates Sources, HTTP requests, tools and DSH events into calls on it (`docs/007-architecture.md:5-7`).

- `src/core/`: `engine.ts` is the single transactional entry point (`src/core/engine.ts:1`, `src/core/engine.ts:24`), `ports.ts` defines the interfaces the core depends on (`src/core/ports.ts:1`), and `model.ts` holds the domain types (`src/core/model.ts:1`).
- `src/app/`: the composition root `runtime.ts` (`src/app/runtime.ts:59`), the pass scheduler `passes.ts` (`src/app/passes.ts:22`), the SQLite store `store.ts` (`src/app/store.ts:51`), the effect queue `effects.ts` (`src/app/effects.ts:46`), the outbox `outbox.ts` (`src/app/outbox.ts:22`), the management HTTP routes `http.ts` (`src/app/http.ts:31`), plus sessions, settings, prompts, assessment, resources and views.
- `src/sources/`: the Source registry (`src/sources/registry.ts:13`), the host interfaces (`src/sources/host.ts:23`), and the GitHub and Feishu implementations under `src/sources/github*.ts` and `src/sources/feishu*.ts`.
- `src/executor/`: the DSH executor (`src/executor/dsh.ts:1`) and background job handling (`src/executor/background.ts:1`).
- `src/client/`: the React web panel (`package.json:34-43`).
- `prompts/`, `skills/`, `docs/`, `tests/`: agent prompt text, bundled Source skills, the numbered design documents, and the test suite (`docs/007-architecture.md:407-447`).

The bundle layer is `cordis.patch.yml`, which inserts the main plugin, the GitHub Source, the optional disabled Feishu Source, and the agent presets (`cordis.patch.yml:4-12`, `cordis.patch.yml:20-26`). Package exports expose the main entry, the client, and the two watch entries (`package.json:11-21`).

## Runtime and agent loop

`Runtime` is the composition root and lifecycle manager (`src/app/runtime.ts:1`). It locks the state directory before opening SQLite so concurrent processes cannot corrupt or double-migrate state (`src/app/runtime.ts:90-93`), constructs the Store, Setup, Engine, registry, effects, outbox and other parts, and exposes the `SourceHost` service to Source plugins (`src/app/runtime.ts:50-51`, `src/app/runtime.ts:59`).

Work advances in passes. `Passes` starts a two second interval (`src/app/passes.ts:28`), coalesces concurrent callers into one follow-up pass (`src/app/passes.ts:56-62`), kicks due effects and then calls `Engine.evaluateDue` (`src/app/passes.ts:63-68`). `evaluateDue` requeues overdue Evals, starts Evals whose Threads have queued Triggers, and resumes ended tickets reached by a person while processing was paused (`src/core/engine.ts:75-85`).

`Engine` is the only writer of Triggers, Threads, Decisions, Tickets and Assignments, and all its methods are synchronous (`src/core/engine.ts:20-24`, `docs/007-architecture.md:46-48`). Ports enqueue external work inside the transaction, and adapters perform it after commit (`docs/007-architecture.md:48`). `receive` wraps intake in `repo.atomic` (`src/core/engine.ts:48`), and `decide` wraps the Eval decision the same way (`src/core/engine.ts:100`).

External work is a durable SQLite-backed effect queue. `Effects` persists side effects inside command transactions and dispatches them after commit, with per-kind handlers, concurrency limits, exponential backoff and health reporting (`src/app/effects.ts:42-46`). The effect kinds are assessment, launch, delivery, relay, notice and reply (`src/app/effects.ts:11-24`).

The Executor gives each ticket one persistent worker session named `worker-<ticketId>` and one workspace directory (`src/executor/dsh.ts:1`, `src/executor/dsh.ts:24`). Worker slots bound concurrency, with one extra slot reserved for a person's message or a status request (`docs/003-execution.md:57-61`).

## Context handling

Agent instructions are markdown prompt files assembled by `src/app/context.ts`: shared, orchestrator and worker prompts, policy guides, Source skills, CLI notes and team defaults (`src/app/context.ts:7-24`). Most built-in instructions live in `prompts/*.md`, and Source skills live in `skills/dsh-superagent-*/SKILL.md` (`docs/007-architecture.md:600`).

The main Session does not read code to decide. Its assessment context is deliberately bounded: the Trigger text up to 4,000 characters, at most eight related tickets, the Eval policy version, and a Thread window of the first five messages and five on either side, with shorter limits for the rest (`src/app/assessment.ts:37`, `docs/007-architecture.md:540-546`). `orchestrator_eval_read` expands stubs by id within a strict schema that separates message, thread, file, directory and image reads (`src/app/assessment.ts:67-79`).

Sources supply Thread context through `SourceContext`, a capability interface with configuration, trigger intake, KV state, Thread and Ticket operations, and health reporting (`src/sources/host.ts:31-66`). A Source that has no Thread reader tells the assessor so (`src/app/assessment.ts:46-47`).

Worker Sessions use DSH compaction: the preset enables basic compaction, a compact command, and a tool-result pruner with an 8,192 character threshold (`cordis.patch.yml:79-95`). Read caches are bounded in-memory `TextCache` instances and are lost on restart (`docs/007-architecture.md:482`).

## Multi-agent coordination

Two DSH agent presets carry the roles: `dsh-superagent-router` for the main Session and `dsh-superagent-worker` for Executor Sessions (`src/app/sessions.ts:48`). The router preset has the same five second shell and job-wait limits with a smaller routing tool set, and Sessions retain the preset selected at creation (`docs/003-execution.md:27-29`).

Workers get the DSH work tools only: file, search, shell, jobs, web, skill, todo and subagent tools (`src/app/sessions.ts:61-62`). They receive no tools for asking or presenting to a person, changing the profile, scheduling outside worker slots, or messaging other Sessions (`src/app/sessions.ts:56-60`). Worker subagents run under DSH's `standard` preset with the worker's permissions (`docs/003-execution.md:47`, `cordis.patch.yml:104-111`).

The main Session has a wait guard. `noWait` refuses shell commands that run `sleep`, shell timeouts above 30 seconds, and job waits above 5 seconds, because reports and candidates arrive on their own (`src/app/sessions.ts:71-80`). Background shell jobs and subagents keep a worker slot after a turn ends, with a 30 minute limit before jobs are killed and the ticket is reported waiting (`src/executor/dsh.ts:31-32`, `docs/003-execution.md:35`).

Coordination between the roles is domain state, not direct messaging. The Executor reports assignment starts, input delivery, turn ends and worker reports back into the Engine (`src/core/ports.ts:59-69`, `src/executor/dsh.ts:63-64`), and notices relay those facts into the main Session (`docs/007-architecture.md:42`).

## Tools and MCP

The main Session has 14 application tools for reading and routing, ticket management, re-evaluation, proactive assessment, communication, and configuration (`docs/007-architecture.md:492-501`). `orchestrator_route` accepts one to twenty decisions in order and runs each accept, attach, stop or ignore as a separate Engine command (`docs/007-architecture.md:503`). Tool inputs are validated with zod schemas, for example the strict route item schema with per-field checks (`src/app/tools/main.ts:1`, `src/app/tools/main.ts:47-68`).

Each Executor has six application tools: read, acknowledge, report, drop an unrelated Thread, follow a Thread, and hand back a Trigger once (`docs/007-architecture.md:519-528`).

On MCP, the prototype ships no MCP client, server or configuration. Its runtime dependencies are only `proper-lockfile` and `zod` (`package.json:58-60`), and the tools above are Cordis tools registered in process (`src/app/tools/main.ts:1`). Whether the surrounding DSH host exposes MCP tools to these Sessions is Not verified from this repository.

## Data and persistence

State is one SQLite file, `<stateDir>/orchestrator.sqlite`, opened only by the Store (`docs/007-architecture.md:452`, `src/app/store.ts:58-64`). `Store` implements the domain `Repositories` interface plus view queries, versioned settings, outbox receipts and KV state (`src/app/store.ts:46-51`).

Tables hold triggers, dispositions, trigger-thread positions, Threads, Tickets, Decisions, the effect queue, outbox receipts, and a KV area (`src/app/store.ts:72-80`, `docs/007-architecture.md:454-464`). Generated columns and partial indexes define active working sets so a pass scans only active rows (`src/app/store.ts:26-44`).

Typed KV keys are declared once in `src/kv.ts`, grouped by their owning component: schema, settings and prompt versions, the main Session id, per-Session prompt history, Source labels, and the GitHub and Feishu cursors (`src/kv.ts:21-58`). Settings and prompt snapshots are versioned there (`src/kv.ts:25-31`).

`SCHEMA_VERSION` only increases. A newer database refuses to start, and the Store migrates schema 10 to 11 or rejects anything older (`src/app/store.ts:66-68`, `docs/007-architecture.md:486`). The current code deletes nothing, so triggers, decisions, receipts and saved versions grow without bound (`docs/007-architecture.md:484`).

## Strengths

- The domain is isolated from infrastructure by narrow ports for Policy, Assessor, Executor, Outbox and Repositories (`src/core/ports.ts:17-27`, `src/core/ports.ts:59-83`, `src/core/ports.ts:106`).
- A single synchronous Engine owns every aggregate write, so each command is one transaction and adapters act only after commit (`src/core/engine.ts:20-24`, `docs/007-architecture.md:46-48`).
- Durable effects and outbox receipts make delivery retryable and idempotent, with per-conversation ordering (`src/app/effects.ts:42-44`, `src/app/outbox.ts:17-20`).
- Context given to the model is explicitly bounded and paginated instead of unbounded transcript dumps (`src/app/assessment.ts:37`, `docs/007-architecture.md:540-546`).
- The test suite is broad and named by concern, covering runtime, store, policy, sources, panel pages, prompts and model-facing surfaces (`docs/007-architecture.md:407-447`).
- Documentation is numbered and read in order, so each document builds only on earlier ones (`docs/000-philosophy.md:22`).

## Weaknesses

- The README itself says the code is research grade, possibly buggy, and stylistically inconsistent (`README.md:3`).
- Nothing deletes old records, so the database grows without bound (`docs/007-architecture.md:484`).
- One process owns a state directory through a file lock, so the deployment is a single runtime per state directory (`src/app/runtime.ts:90-93`).
- There is no MCP integration, and runtime dependencies are minimal (`package.json:58-60`).
- Executor Sessions run commands without approval as the operator's OS user (`docs/003-execution.md:27`), and the command wrappers are defaults rather than a security boundary (`docs/003-execution.md:80`).
- The model-facing surface is large enough that a dedicated test checks it for drift (`docs/007-architecture.md:602`).

## Open questions

- Trust boundaries: which Trigger fields are trusted, such as the Source's actor and Thread membership, and which are not, such as the body and quotes (`docs/007-architecture.md:616`).
- Deployment isolation: pinning the agent profile to its own DSH installation so upgrades elsewhere do not break it (`docs/007-architecture.md:617`).
- MCP support in the host is Not verified; this repository contains none (`package.json:58-60`).
- Behavior at large state sizes is Not verified; the code has indexes for active work (`src/app/store.ts:26-44`) but no retention policy (`docs/007-architecture.md:484`).
