# opencode-memo glitches — verified findings & fix spec (for heitorrosa/memo)

Scope: `plugins/opencode-memo` as checked out at `5f8425d`. Every `path:line` below was verified against this checkout. Written to be pasted as an issue or fix spec into `heitorrosa/memo`. No API keys, tokens, or personal data included.

## Findings table

| # | Glitch | Evidence (`path:line`) | Measured / observed impact | Smallest fix |
|---|--------|------------------------|----------------------------|--------------|
| 1 | Mid-session system-prefix invalidation: queued reminders are appended once to the mutable session snapshot | `plugins/opencode-memo/plugin.js:82`, `plugins/opencode-memo/hooks.js:446-454`, `plugins/opencode-memo/hooks.js:36-44`, `plugins/opencode-memo/plugin.js:76-83` | Router session: 23 requests, 90.8% hit, 1 PROMPT SWITCH at request #2 re-billing 23.7K tokens at 0% hit. Planner A: 45 requests, 95.4% hit, 12.0K re-bill at #2 | Keep `e.text` byte-stable; render reminders outside the frozen system prefix, or emit them once at session start |
| 2 | Offline fail-open hides missing durable store; unsatisfiable `memory_search` reminder clears without a search | `plugins/opencode-memo/hooks.js:273-289`, `plugins/opencode-memo/plugin.js:76-83`, `plugins/opencode-memo/hooks.js:355-359`, `plugins/opencode-memo/hooks.js:425`, `docs/setup.md:27`, `plugins/opencode-memo/README.md:14-20` | `curl -sS -m 2 http://localhost:8000/mcp` → `Failed to connect to localhost:8000 after 0 ms: Could not connect to server` (`http_code=000`); `search({query:"memo"})` returns only `tools.skill_create`, no `tools.memo_*`; `~/.memo-sync.json` absent | Expose offline status as an agent-visible system line once at start; do not set `searched=true` on `memory_save` when search is unavailable |
| 3 | Background timer + fire-and-forget drift + duplicate skill push contradict the "no background scheduling" design | `plugins/opencode-memo/hooks.js:478-489`, `plugins/opencode-memo/hooks.js:381-410`, `plugins/opencode-memo/hooks.js:412-415`, `plugins/opencode-memo/plugin.js:6`, `plugins/opencode-memo/hooks.js:6`, `plugins/opencode-memo/plugin.js:109`, `plugins/opencode-memo/plugin.js:110-119`, `plugins/opencode-memo/hooks.js:327-346` | 2000 ms `setTimeout` debounce per path; unawaited `checkDrift`; `skill_create` auto-pushes via `skill_put` and `execute.after` can push the same skill again | Remove or gate `setTimeout` drift; dedupe `skill_put` after `skill_create` |
| 4 | Frozen orientation template is byte-stable per session, but per-turn reminder append defeats the freeze | `plugins/opencode-memo/templates/hermes-block.md:1-5`, `plugins/opencode-memo/plugin.js:49-59`, `plugins/opencode-memo/plugin.js:82`, `plugins/opencode-memo/hooks.js:260-269` | Good: `snapshot(sid)` pins `e.text` from `transform("", {...})` once per session (`plugins/opencode-memo/plugin.js:49-59`). Bad: `contextSystem` mutates `e.text` on the first queued reminder | Fix via #1; leave `snapshot()` / `transform()` unchanged |

## 1. Mid-session system-prefix invalidation (highest impact)

`plugins/opencode-memo/plugin.js:49-59` resolves `e.promise = onSessionStart({}).then((r) => transform("", { memoryMd: ... }))` once per session and pins `e.text` so renders are byte-identical. Then `plugins/opencode-memo/plugin.js:78-83` calls `contextSystem(e, guard(sid))` on every `context` render and pushes the result into `event.system`. `plugins/opencode-memo/hooks.js:446-454` appends queued reminders to `e.text` and clears `g.pending`:

```js
export function contextSystem(e, g) {
  if (g.pending.length > 0) {
    e.text += "\n\n" + g.pending.join("\n");
    g.pending.length = 0;
  }
  return e.text;
}
```

`guardBefore` (`plugins/opencode-memo/hooks.js:421-444`) is called from `plugins/opencode-memo/plugin.js:87-89` on `execute.before`. On the first non-memo tool call it queues `REMIND_SEARCH` (`plugins/opencode-memo/hooks.js:440-443`); SKILL.md writes queue `REMIND_SKILL` (`plugins/opencode-memo/hooks.js:433-438`); skill-use drift queues `REMIND_DRIFT` (`plugins/opencode-memo/hooks.js:394`, `plugins/opencode-memo/hooks.js:407`). The next context render therefore changes the system prompt at turn 2, after turn 1 was already cached.

Exact source strings:
- `plugins/opencode-memo/hooks.js:36-38`: `memo: no memory_search yet this session — search persistent memory before acting (memory_search), and memory_save corrections or preferences as they land.`
- `plugins/opencode-memo/hooks.js:39-41`: `memo: writing a SKILL.md with no skill_put this session — index it with skill_put(name, description, body) so future sessions sync it back.`
- `plugins/opencode-memo/hooks.js:42-44`: `memo: local ${name}/SKILL.md differs from the indexed copy — re-run skill_sync (or skill_put) to converge before relying on it.`
- `plugins/opencode-memo/templates/hermes-block.md:2` (and fallback at `plugins/opencode-memo/hooks.js:25`): `skill_sync(harness:"opencode", known:<local name/hash list>)`

Observed rendered form of the search reminder in the router session (capitalized prefix): `MEMO: no memory_search yet this session — search persistent memory before acting (memory_search), and memory_save corrections or preferences as they land.`

Measured cache impact (`acp_cache full`):
- Router session: **23 requests, 90.8% hit**, 1 PROMPT SWITCH at request #2 re-billing **23.7K tokens at 0% hit**.
- Planner A: **45 requests, 95.4% hit**, **12.0K re-bill at #2**.

Reproduction: start a session with the plugin loaded, make one non-memo tool call, then continue to turn 2; `acp_cache full` reports `PROMPT SWITCHES (host rewrote system prompt)` at request #2 with `hit 0.0%`. Subsequent renders are byte-stable again because reminders append once, so the cost is one avoidable mid-session invalidation. Note `plugins/opencode-memo/test/guard-prefix.test.js:1-43` explicitly asserts this append-to-`e.text` design, so the test must be updated alongside the fix.

Smallest fix: do not mutate `e.text`. Return the frozen snapshot as `event.system` and surface queued reminders as a separate, non-frozen channel (or emit all reminders only once at session start before request #1, so no switch occurs mid-session).

## 2. Offline fail-open hides a missing durable store

`plugins/opencode-memo/hooks.js:273-289` wraps `onSessionStart` in `try/catch`; on any failure it only calls `console.warn(\`memo session start: ${e.message} — continuing with stale .md\`)` (`plugins/opencode-memo/hooks.js:286`) and returns `{ stale: true, warning: String(e.message ?? e) }` (`plugins/opencode-memo/hooks.js:287`). `plugins/opencode-memo/plugin.js:49-59` ignores `stale`/`warning` and builds the snapshot from `[r?.summary, r?.nudge].filter(Boolean).join("\n\n")` — both undefined offline — so the cached text is only the orientation block. `setup(ctx)` still returns `{name:"opencode-memo", setup(init)}` (`plugins/opencode-memo/plugin.js:26`, `plugins/opencode-memo/plugin.js:39-41`), so there is no agent-visible sign of disconnection.

On this machine `MEMO_ENDPOINT` is unset (default `http://localhost:8000/mcp`, `plugins/opencode-memo/hooks.js:12`), `curl -sS -m 2 http://localhost:8000/mcp` fails with `Failed to connect to localhost:8000 after 0 ms: Could not connect to server` (`http_code=000`), `~/.memo-sync.json` is absent, and `execute` → `search({query:"memo"})` exposes only `tools.skill_create` — none of the 8 `tools.memo_*` documented in `docs/setup.md:27` and `plugins/opencode-memo/README.md:14-20` (the name list lives in `plugins/opencode-memo/hooks.js:355-359`: `memory_search`, `memory_save`, `memory_delete`, `skill_create`, `skill_put`, `skill_get`, `skill_sync`, `skill_install`).

Worse, `plugins/opencode-memo/hooks.js:425` sets `g.searched = true` for `memory_save` as well as `memory_search`, so the unsatisfiable `REMIND_SEARCH` reminder clears without a search ever happening; the then-registered `tools.skill_create` reports `written; server push deferred (offline)` (`plugins/opencode-memo/hooks.js:345`) and logs `memo skill_create: ${e.message} — file written, push deferred` (`plugins/opencode-memo/hooks.js:341`), again only to the console.

Smallest fix: put the `{stale:true,warning}` text into the frozen system block once at session start only when the state changes (so no mid-session cache invalidation); only set `g.searched = true` for an actual `memory_search` call, and suppress `REMIND_SEARCH` when no search tool is registered.

## 3. Background timer, fire-and-forget drift, duplicate push

- `plugins/opencode-memo/hooks.js:478-489`: `onAfterWrite` uses `clearTimeout` / `setTimeout(..., 2000)` per resolved path and logs `memo after-write: ${e.message}` (`plugins/opencode-memo/hooks.js:486`). This contradicts `plugins/opencode-memo/plugin.js:6` (`No background scheduling, no idle flush, no polling (M-030)`), `plugins/opencode-memo/hooks.js:6`, and `plugins/opencode-memo/plugin.js:109` (`never background`).
- `plugins/opencode-memo/hooks.js:381-410` (`checkDrift`) and `plugins/opencode-memo/hooks.js:412-415` (`maybeDrift`) are called unawaited from `plugins/opencode-memo/hooks.js:427` and `plugins/opencode-memo/hooks.js:430`; the `execute.before` hook itself is synchronous (`plugins/opencode-memo/plugin.js:87-89`), so drift work is fire-and-forget and can queue a reminder after the hook returns.
- `plugins/opencode-memo/plugin.js:110-119` calls `onAfterWrite` for native `skill_create` / `skill_update` events, while `createSkillCreateTool` already calls `pushSkill(filePath)` + `syncApply(dir)` directly in `execute` (`plugins/opencode-memo/hooks.js:327-346`), so a `skill_create` can push twice.

Smallest fixes: make `onAfterWrite` synchronous (or explicitly gate the debounce behind a documented config flag and update the M-030 claim); make `maybeDrift` awaitable or explicitly drop the drift reminder if it lands after the render; dedupe by skipping `execute.after` `skill_create` when the harness-side tool already pushed (or track pushed paths in one set).

## 4. Frozen prefix is the right mechanism

`plugins/opencode-memo/templates/hermes-block.md:1-5` is read by `transform` (`plugins/opencode-memo/hooks.js:260-269`), pinned per session by `snapshot(sid)` (`plugins/opencode-memo/plugin.js:49-59`), and re-pushed on every `context` render (`plugins/opencode-memo/plugin.js:82`) so it survives compaction (`plugins/opencode-memo/plugin.js:92-104`). That design is sound; only the reminder append in `contextSystem` (`plugins/opencode-memo/hooks.js:446-454`) breaks byte-stability.
