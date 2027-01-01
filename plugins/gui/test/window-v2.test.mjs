import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"
import { registerHooks, stripTypeScriptTypes } from "node:module"

const pluginStub = `
export function defineWindow(setup) { return { kind: "window", setup } }
export const Plugin = { define: (spec) => spec }
`
const rpcStub = `export const Rpc = { define: (spec) => spec }`
const uiStub = `
const node = (kind) => (...args) => ({ kind, args });
export const box = node("box");
export const row = node("row");
export const col = node("col");
export const frame = node("frame");
export const spacer = node("spacer");
export const divider = node("divider");
export const text = node("text");
export const rich = node("rich");
export const icon = node("icon");
export const button = node("button");
export const pill = node("pill");
export const badge = node("badge");
export const hex = (color) => ({ hex: color });
export const each = (items, key, version, build) => ({ kind: "each", count: items.length });
`

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (["@opencode/plugin", "@opencode/plugin/rpc", "@opencode/ui"].includes(specifier)) {
      return { url: `stub:${specifier}`, shortCircuit: true }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url === "stub:@opencode/plugin") return { format: "module", source: pluginStub, shortCircuit: true }
    if (url === "stub:@opencode/plugin/rpc") return { format: "module", source: rpcStub, shortCircuit: true }
    if (url === "stub:@opencode/ui") return { format: "module", source: uiStub, shortCircuit: true }
    if (url.endsWith(".ts")) {
      const source = stripTypeScriptTypes(fs.readFileSync(fileURLToPath(url), "utf8"), { mode: "strip" })
      return { format: "module", source, shortCircuit: true }
    }
    return nextLoad(url, context)
  },
})

const timers = []
globalThis.task = {
  delay(seconds, callback) {
    const handle = {
      seconds,
      callback,
      cancelled: false,
      cancel() { handle.cancelled = true },
    }
    timers.push(handle)
    return handle
  },
  spawn(callback) {
    callback()
    return { cancel() {} }
  },
  defer(callback) {
    callback()
    return { cancel() {} }
  },
  cancel() {},
}

function view() {
  let memos = 0
  return {
    get memos() { return memos },
    Memo(key, version, build) {
      memos++
      assert.equal(typeof version, "number")
      return build()
    },
    Handler(fn) { return fn },
  }
}

function find(node, pred) {
  if (!node || typeof node !== "object") return []
  const hits = pred(node) ? [node] : []
  for (const arg of node.args ?? []) {
    if (Array.isArray(arg)) {
      for (const child of arg) hits.push(...find(child, pred))
    } else if (arg && typeof arg === "object") {
      hits.push(...find(arg, pred))
    }
  }
  return hits
}

function labels(tree) {
  const texts = find(tree, (n) => n.kind === "text").map((n) => String(n.args[0]))
  const controls = find(tree, (n) => ["button", "pill", "badge"].includes(n.kind) && n.args[0]?.text)
    .map((n) => String(n.args[0].text))
  return [...texts, ...controls]
}

function press(tree, text) {
  const btn = find(tree, (n) => n.kind === "button" && n.args[0]?.text === text)[0]
  assert.ok(btn, `button ${text} exists`)
  return btn.args[0].onPress()
}

const BASE_SNAPSHOT = {
  root: "ses_demo",
  tasks: [
    { id: "t-1", title: "Implement G2", status: "running", agent: "worker", attempts: 1, session_id: "ses_11111111" },
    { id: "t-2", title: "Fix docs", status: "done", agent: "main", ended_at: 1700000000 },
  ],
  messages: [{ seq: 1, type: "status", from: "main", to: "worker", body: "t-1 update", ts: 1700000000 }],
}
const GOAL_ADVISORY =
  "[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work."

function makeCtx({ rpcCalls, httpCalls, tabsOpened, snapshot, stableHttp = false } = {}) {
  const signals = []
  const slots = []
  const panels = []
  const disposing = []
  let sessionPolls = 0
  const server = {
    async RpcAsync(rpcId, method, input) {
      rpcCalls.push([rpcId, method, input])
      const json = typeof snapshot === "function"
        ? snapshot(rpcCalls.length)
        : snapshot ?? BASE_SNAPSHOT
      return { ok: true, status: 200, json }
    },
    async RequestAsync(method, path) {
      httpCalls.push([method, path])
      const bump = stableHttp ? 0 : sessionPolls * 50
      if (path === "/api/session") {
        sessionPolls++
        return {
          ok: true,
          status: 200,
          json: {
            data: [
              { id: "ses_main0001", tokens: { input: 100, output: 50, cache: { read: 300 + bump, write: 20 } }, cost: 0.12 },
              { id: "ses_child001", parentID: "ses_main0001" },
              ...Array.from({ length: 60 }, (_, i) => ({ id: `ses_extra${i}`, parentID: "ses_main0001" })),
            ],
            cursor: null,
          },
        }
      }
      if (path === "/api/session/ses_main0001") {
        return {
          ok: true,
          status: 200,
          json: { data: { id: "ses_main0001", tokens: { input: 100, output: 50, cache: { read: 300 + bump, write: 20 } }, cost: 0.12 } },
        }
      }
      if (path === "/api/session/ses_child001") {
        return { ok: true, status: 200, json: { data: { id: "ses_child001", tokens: { input: 50, output: 10, cache: { read: 100 } } } } }
      }
      return { ok: true, status: 200, json: {} }
    },
  }
  return {
    signals,
    slots,
    panels,
    dispose() { for (const cb of disposing) cb() },
    CreateSignal() {
      let n = 0
      const sig = { Fire() { n++ }, Version() { return n } }
      signals.push(sig)
      return sig
    },
    GetService(name) {
      if (name === "Server") return server
      if (name === "Tabs") return { async Open(spec) { tabsOpened.push(spec); return "tab-1" } }
      return {}
    },
    AddSlot(spec) { slots.push(spec) },
    AddPanel(spec) { panels.push(spec) },
    Disposing: { Connect(cb) { disposing.push(cb) } },
  }
}

test("window half registers composer.toolbar slot, pinned board panel and polls snapshot", async () => {
  const rpcCalls = []
  const httpCalls = []
  const tabsOpened = []
  const ctx = makeCtx({ rpcCalls, httpCalls, tabsOpened })
  const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.ts", import.meta.url))).href
  const mod = await import(initUrl)
  assert.equal(mod.default.kind, "window")
  mod.default.setup(ctx)

  const headerSlot = ctx.slots.find((s) => s.at === "composer.toolbar")
  const panel = ctx.panels.find((p) => p.id === "board")
  assert.ok(headerSlot, "composer.toolbar slot registered")
  assert.equal(ctx.slots.find((s) => s.id === "cache-status")?.at, "composer.toolbar")
  assert.ok(!ctx.slots.some((s) => s.at === "session.header"), "no session.header slot registered")
  assert.ok(!ctx.slots.some((s) => s.at === "window.bottom"), "no window.bottom slot registered")
  assert.ok(panel, "board panel registered")
  assert.equal(typeof panel.list, "function", "board panel is an instance panel")
  const tabs = panel.list("ses_main0001", {})
  assert.equal(tabs.length, 1)
  assert.equal(tabs[0].instance, "board")
  assert.equal(tabs[0].pinned, true, "board tab is pinned")
  assert.equal(rpcCalls.length, 0, "no snapshot RPC before a session renders")
  assert.equal(httpCalls.length, 0, "no cache GET before a session renders")
  assert.equal(timers.length, 0, "no poll timers before a session renders")

  const v = view()
  headerSlot.render(v, { sessionId: "ses_main0001" })
  assert.ok(timers.some((t) => t.seconds === 15), "15s cache poll")
  assert.ok(rpcCalls.every(([, , input]) => input.sessionID === "ses_main0001"), "no empty-session RPC")
  panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(timers.some((t) => t.seconds === 12), "12s board poll")
  assert.equal(rpcCalls[0][0], "gui")
  assert.equal(rpcCalls[0][1], "snapshot")
  assert.equal(rpcCalls[0][2].sessionID, "ses_main0001", "first render triggers snapshot with real sessionId")
  assert.ok(httpCalls.some(([method, path]) => method === "GET" && path === "/api/session"), "session GET called")
  await new Promise((resolve) => setImmediate(resolve))

  const bottomTree = headerSlot.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(bottomTree).some((s) => s.includes("tok · cache hit")), "cache status label rendered")
  assert.equal(labels(bottomTree).filter((s) => s === "cache status: unavailable").length, 0, "no unavailable label")

  const beforeCacheGets = httpCalls.length
  for (const t of timers.filter((t) => t.seconds === 15 && !t.cancelled)) t.callback()
  await new Promise((resolve) => setImmediate(resolve))
  const tickGets = httpCalls.slice(beforeCacheGets)
  assert.ok(tickGets.length > 0 && tickGets.length <= 10, `cache tick GETs bounded: ${tickGets.length}`)
  assert.ok(tickGets.every(([method, p]) => method === "GET" && p.startsWith("/api/session")), "V2 /api/session paths only")
  assert.ok(!tickGets.some(([, p]) => p.endsWith("/message")), "no full transcript refetch")
  const afterPollLabels = labels(headerSlot.render(v, { sessionId: "ses_main0001" }))
  assert.ok(afterPollLabels.some((s) => s.includes("↑")), `trend arrow rendered: ${JSON.stringify(afterPollLabels)}`)

  const tree = panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(tree).includes("Board"))
  assert.ok(labels(tree).includes("Implement G2"))
  assert.ok(labels(tree).includes("Ready") && labels(tree).includes("Working") && labels(tree).includes("Review"))
  assert.ok(!labels(tree).includes("Back") && !labels(tree).some((s) => s.startsWith("Done (")))

  await press(tree, "Pipeline")
  const pipe = panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(pipe).includes("Stage"))
  assert.ok(!labels(pipe).includes("Back") && !labels(pipe).some((s) => s.startsWith("Done (")))
  await press(pipe, "Columns")
  const columns = panel.render(v, { sessionId: "ses_main0001" })
  const card = find(columns, (n) => n.kind === "box" && labels(n).includes("Implement G2"))[0]
  await card.args[0].onPress()
  const detail = panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(detail).includes("Related messages"))
  assert.ok(labels(detail).some((s) => s.startsWith("Open 11111111")))

  await press(detail, "Close")
  await press(headerSlot.render(v, { sessionId: "ses_main0001" }), labels(headerSlot.render(v, { sessionId: "ses_main0001" })).find((s) => s.includes("cache hit")))
  const overlay = ctx.slots.find((s) => s.at === "window.overlay")
  assert.ok(overlay, "popup overlay slot registered")
  assert.ok(labels(overlay.render(v, {})).includes("Request"))
  assert.ok(v.memos >= 5, "view.Memo used for renders")

  const before = rpcCalls.length
  for (const t of timers.filter((t) => !t.cancelled)) t.callback()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(rpcCalls.length > before, "poll triggers snapshot refresh")

  const beforeSwitchGets = httpCalls.length
  panel.render(v, { sessionId: "ses_other0002" })
  headerSlot.render(v, { sessionId: "ses_other0002" })
  await new Promise((resolve) => setImmediate(resolve))
  const lastRpc = rpcCalls.at(-1)
  assert.equal(lastRpc[2].sessionID, "ses_other0002", "session switch refetches snapshot")
  assert.ok(httpCalls.slice(beforeSwitchGets).some(([method, path]) => method === "GET" && path === "/api/session"), "session switch refetches cache")
  assert.ok(rpcCalls.every(([, , input]) => input && input.sessionID), "no empty-session snapshot RPC")
})

test("board panel renders goal fields, stale badge and polls goal version", async () => {
  const rpcCalls = []
  const httpCalls = []
  const tabsOpened = []
  const initialGoal = {
    version: 3,
    headline: "Ship explicit main-only Goal Expansion",
    constraints: ["Keep renderGoalBlock exact", "No silent paraphrase"],
    updated_at: 1700000000,
    expanded: true,
    source_prompt: "TOP_SECRET_SOURCE_PROMPT",
    expansion: { architecture: ["TOP_SECRET_ARCH"], non_goals: ["TOP_SECRET_NON_GOAL"], open_gaps: ["TOP_SECRET_GAP"] },
  }
  let currentGoal = initialGoal
  const ctx = makeCtx({
    rpcCalls,
    httpCalls,
    tabsOpened,
    snapshot: (calls) => ({
      ...BASE_SNAPSHOT,
      goal: calls === 1 ? currentGoal : { ...currentGoal, version: 4, headline: "Refreshed goal headline" },
      tasks: [
        ...BASE_SNAPSHOT.tasks,
        { id: "t-3", title: "Active stale task", status: "running", agent: "worker", goal_version: 1, goal_stale: true },
        { id: "t-4", title: "Old done task", status: "done", goal_version: 1 },
      ],
    }),
  })
  const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.ts", import.meta.url))).href
  const mod = await import(initUrl)
  mod.default.setup(ctx)
  const v = view()
  const panel = ctx.panels.find((p) => p.id === "board")
  const render = () => panel.render(v, { sessionId: "ses_main0001" })
  render()
  await new Promise((resolve) => setImmediate(resolve))
  const tree = render()
  const ls = labels(tree)

  assert.ok(ls.includes("## Goal (v3)"))
  assert.ok(ls.includes("Ship explicit main-only Goal Expansion"))
  assert.ok(ls.includes("- Keep renderGoalBlock exact"))
  assert.ok(ls.includes("- No silent paraphrase"))
  assert.ok(ls.includes("Source prompt: TOP_SECRET_SOURCE_PROMPT"))
  assert.ok(ls.includes("Architecture:"))
  assert.ok(ls.includes("- TOP_SECRET_ARCH"))
  assert.ok(ls.includes("Non-goals:"))
  assert.ok(ls.includes("- TOP_SECRET_NON_GOAL"))
  assert.ok(ls.includes("Open gaps:"))
  assert.ok(ls.includes("- TOP_SECRET_GAP"))
  assert.ok(!ls.includes(GOAL_ADVISORY))
  assert.equal(ls.filter((s) => s === "stale").length, 1, "stale marker only on active stale task")
  const staleCard = find(tree, (n) => n.kind === "box" && labels(n).includes("Active stale task"))[0]
  assert.ok(staleCard && labels(staleCard).includes("stale"))
  const doneCard = find(tree, (n) => n.kind === "box" && labels(n).includes("Old done task"))[0]
  assert.ok(!doneCard || !labels(doneCard).includes("stale"))

  await press(tree, "Pipeline")
  const pipe = render()
  assert.ok(labels(pipe).includes("## Goal (v3)"))
  assert.ok(labels(pipe).includes("- TOP_SECRET_ARCH"))
  assert.equal(labels(pipe).filter((s) => s === "stale").length, 1)
  await press(pipe, "Columns")
  const columns = render()
  const card = find(columns, (n) => n.kind === "box" && labels(n).includes("Active stale task"))[0]
  await card.args[0].onPress()
  const popup = render()
  assert.ok(labels(popup).includes("stale"), "popup infoRows shows stale")
  await press(popup, "Close")

  const poll = timers.filter((t) => t.seconds === 12 && !t.cancelled).pop()
  const before = rpcCalls.length
  poll.callback()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(rpcCalls.length > before)
  assert.ok(labels(render()).includes("## Goal (v4)"), "12s poll refreshes goal version")
  assert.ok(labels(render()).includes("Refreshed goal headline"))

  currentGoal = { ...initialGoal, expanded: false }
  poll.callback()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(labels(render()).includes(GOAL_ADVISORY), "unexpanded goal shows exact advisory")
})

test("identical polls do not bump signal version and Disposing cancels both polls", async () => {
  const rpcCalls = []
  const httpCalls = []
  const ctx = makeCtx({ rpcCalls, httpCalls, stableHttp: true })
  const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.ts", import.meta.url))).href
  const mod = await import(initUrl)
  mod.default.setup(ctx)
  const v = view()
  ctx.slots.find((s) => s.id === "cache-status").render(v, { sessionId: "ses_main0001" })
  ctx.panels.find((p) => p.id === "board").render(v, { sessionId: "ses_main0001" })
  await new Promise((resolve) => setImmediate(resolve))

  const versions = () => ctx.signals.map((s) => s.Version())
  const cacheTick = () => timers.filter((t) => t.seconds === 15 && !t.cancelled).at(-1).callback()
  const boardTick = () => timers.filter((t) => t.seconds === 12 && !t.cancelled).at(-1).callback()
  // Warm up once so trend arrows settle (they are derived from the prior summary).
  cacheTick()
  boardTick()
  await new Promise((resolve) => setImmediate(resolve))

  const before = versions()
  const beforeGets = httpCalls.length
  cacheTick()
  boardTick()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(httpCalls.length - beforeGets <= 10, "cache tick GETs bounded")
  assert.deepEqual(versions(), before, "identical snapshots do not Fire signals")

  const activeCache = timers.filter((t) => t.seconds === 15 && !t.cancelled).at(-1)
  const activeBoard = timers.filter((t) => t.seconds === 12 && !t.cancelled).at(-1)
  ctx.dispose()
  assert.equal(activeCache.cancelled, true, "cache delay cancelled on Disposing")
  assert.equal(activeBoard.cancelled, true, "board delay cancelled on Disposing")

  const afterDispose = versions()
  activeCache.callback()
  activeBoard.callback()
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(versions(), afterDispose, "in-flight results ignored after dispose")
})

test("readBoardSnapshot projects bounded task and message fields", async () => {
  const tmp = fs.mkdtempSync("/tmp/opencode/gui-bounds-")
  const oldHome = process.env.HOME
  process.env.HOME = tmp
  try {
    const dir = `${tmp}/.local/share/opencode/board`
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(`${dir}/bind.json`, JSON.stringify({}))
    fs.writeFileSync(`${dir}/ses_root.json`, JSON.stringify({
      root: "ses_root",
      messages: Array.from({ length: 150 }, (_, i) => ({
        seq: i, type: "status", from: "main", to: "worker", body: "x".repeat(600),
        text: "y", ts: 1700000000 + i, secret: "SECRET_MSG",
      })),
      goal: { version: 2, headline: "Goal", constraints: ["C1"], updated_at: 1700000000, expanded: true },
    }))
    const tasks = {}
    for (let i = 0; i < 250; i++) {
      tasks[`t-${i}`] = {
        id: `t-${i}`, status: i < 5 ? "running" : "done", title: "Task", agent: "worker",
        attempts: 1, evidence: Array.from({ length: 40 }, () => "e"), secret: "SECRET_TASK",
      }
    }
    fs.writeFileSync(`${dir}/ses_root.tasks.json`, JSON.stringify({ tasks }))
    const indexUrl = pathToFileURL(fileURLToPath(new URL("../src/index.ts", import.meta.url))).href
    const { readBoardSnapshot } = await import(indexUrl)
    const snap = await readBoardSnapshot("ses_root")
    assert.ok(snap.tasks.length <= 200, "tasks capped")
    assert.equal(snap.messages.length, 100, "messages capped")
    assert.equal(snap.tasks.find((t) => t.id === "t-0").goal_stale, true, "goal_stale kept")
    assert.ok(snap.tasks.every((t) => !("secret" in t) && t.evidence.length <= 12), "task fields projected and capped")
    assert.ok(snap.messages.every((m) => !("secret" in m) && m.body.length <= 500), "message fields projected and capped")
    assert.ok(!JSON.stringify(snap).includes("SECRET"))
  } finally {
    if (oldHome === undefined) delete process.env.HOME
    else process.env.HOME = oldHome
    fs.rmSync(tmp, { recursive: true, force: true })
  }
})

test("readBoardSnapshot extracts goal fields and stamps goal_stale on active tasks only", async () => {
  const tmp = fs.mkdtempSync("/tmp/opencode/gui-goal-")
  const oldHome = process.env.HOME
  process.env.HOME = tmp
  try {
    const dir = `${tmp}/.local/share/opencode/board`
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(`${dir}/bind.json`, JSON.stringify({}))
    fs.writeFileSync(`${dir}/ses_root.json`, JSON.stringify({
      root: "ses_root",
      messages: [],
      goal: {
        version: 2,
        headline: "Exact headline",
        constraints: ["C1", "c".repeat(300)],
        updated_at: 1700000000,
        expanded: true,
        source_prompt: "SECRET_SOURCE_PROMPT" + "p".repeat(4500),
        expansion: {
          architecture: Array.from({ length: 15 }, (_, i) => `SECRET_ARCH_${i}_` + "a".repeat(300)),
          non_goals: ["SECRET_NON_GOAL"],
          open_gaps: ["SECRET_GAP"],
        },
      },
    }))
    fs.writeFileSync(`${dir}/ses_root.tasks.json`, JSON.stringify({
      tasks: {
        "t-a": { id: "t-a", status: "running", goal_version: 1 },
        "t-b": { id: "t-b", status: "done", goal_version: 1 },
        "t-c": { id: "t-c", status: "review", goal_version: 2, goal_stale: true },
      },
    }))
    const indexUrl = pathToFileURL(fileURLToPath(new URL("../src/index.ts", import.meta.url))).href
    const { readBoardSnapshot } = await import(indexUrl)
    const snap = await readBoardSnapshot("ses_root")
    assert.deepEqual(
      Object.keys(snap.goal).sort(),
      ["constraints", "expanded", "expansion", "headline", "source_prompt", "updated_at", "version"],
    )
    assert.equal(snap.goal.expanded, true)
    assert.equal(snap.goal.source_prompt.length, 4000, "source_prompt capped at 4000")
    assert.ok(snap.goal.source_prompt.startsWith("SECRET_SOURCE_PROMPT"))
    assert.equal(snap.goal.constraints.length, 2)
    assert.ok(snap.goal.constraints.every((c) => c.length <= 200), "constraints capped at 200 chars")
    assert.equal(snap.goal.expansion.architecture.length, 12, "expansion array capped at 12")
    assert.ok(snap.goal.expansion.architecture.every((c) => c.length <= 200), "expansion items capped at 200 chars")
    assert.deepEqual(snap.goal.expansion.non_goals, ["SECRET_NON_GOAL"])
    assert.deepEqual(snap.goal.expansion.open_gaps, ["SECRET_GAP"])
    assert.equal(snap.tasks.find((t) => t.id === "t-a").goal_stale, true)
    assert.equal("goal_stale" in snap.tasks.find((t) => t.id === "t-b"), false)
    assert.equal("goal_stale" in snap.tasks.find((t) => t.id === "t-c"), false)
    assert.ok(!JSON.stringify(snap.tasks).includes("SECRET"))
  } finally {
    if (oldHome === undefined) delete process.env.HOME
    else process.env.HOME = oldHome
    fs.rmSync(tmp, { recursive: true, force: true })
  }
})

test("cache-status slot is at composer.toolbar and unwraps V2 {data} envelopes", async () => {
  const rpcCalls = []
  const httpCalls = []
  const ctx = makeCtx({ rpcCalls, httpCalls, stableHttp: true })
  const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.ts", import.meta.url))).href
  const mod = await import(initUrl)
  mod.default.setup(ctx)

  const slot = ctx.slots.find((s) => s.id === "cache-status")
  assert.ok(slot, "cache-status slot registered")
  assert.equal(slot.at, "composer.toolbar")
  assert.ok(!ctx.slots.some((s) => s.at === "session.header"), "no session.header slot")
  assert.ok(ctx.slots.find((s) => s.id === "cache-status-popup" && s.at === "window.overlay"), "popup at window.overlay")

  const v = view()
  slot.render(v, { sessionId: "ses_main0001" })
  await new Promise((resolve) => setImmediate(resolve))
  const ls = labels(slot.render(v, { sessionId: "ses_main0001" }))
  assert.ok(ls.includes("630 tok · cache hit 73% (75%)"), `summary from {data:[...]}/{data:{...}}: ${JSON.stringify(ls)}`)
  assert.ok(!ls.some((s) => s === "cache status: unavailable"), "no duplicate unavailable text")
  assert.ok(rpcCalls.length === 0, "cache slot does not call snapshot RPC")
})

test("gui/ script folder is self-contained: relative imports stay inside gui/", () => {
  const guiDir = fileURLToPath(new URL("../gui", import.meta.url))
  const rootDir = fileURLToPath(new URL("..", import.meta.url))
  const files = []
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name)
      if (entry.isDirectory()) walk(full)
      else if (entry.name.endsWith(".ts")) files.push(full)
    }
  }
  walk(guiDir)
  assert.ok(files.length > 0, "gui/ has TypeScript sources")
  const relSpec = /^\s*(?:import|export)\b.*?\bfrom\s*["'](\.[^"']+)["']|^\s*import\s*["'](\.[^"']+)["']/gm
  for (const file of files) {
    const source = fs.readFileSync(file, "utf8")
    for (const match of source.matchAll(relSpec)) {
      const spec = match[1] ?? match[2]
      const target = path.resolve(path.dirname(file), spec)
      assert.ok(
        target === guiDir || target.startsWith(guiDir + path.sep),
        `${path.relative(rootDir, file)}: relative import ${spec} escapes gui/`,
      )
    }
  }
})
