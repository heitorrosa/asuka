import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { fileURLToPath, pathToFileURL } from "node:url"
import { registerHooks, stripTypeScriptTypes } from "node:module"

const pluginStub = `export function defineWindow(setup) { return { kind: "window", setup } }`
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
    if (specifier === "@opencode/plugin" || specifier === "@opencode/ui") {
      return { url: `stub:${specifier}`, shortCircuit: true }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url === "stub:@opencode/plugin") return { format: "module", source: pluginStub, shortCircuit: true }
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
    timers.push({ seconds, callback })
    return { cancel() {} }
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

function makeCtx({ rpcCalls, httpCalls, tabsOpened }) {
  const signals = []
  const slots = []
  const panels = []
  let sessionPolls = 0
  const server = {
    async RpcAsync(rpcId, method, input) {
      rpcCalls.push([rpcId, method, input])
      return {
        ok: true,
        status: 200,
        json: {
          root: "ses_demo",
          tasks: [
            { id: "t-1", title: "Implement G2", status: "running", agent: "worker", attempts: 1, session_id: "ses_11111111" },
            { id: "t-2", title: "Fix docs", status: "done", agent: "main", ended_at: 1700000000 },
          ],
          messages: [{ seq: 1, type: "status", from: "main", to: "worker", body: "t-1 update", ts: 1700000000 }],
        },
      }
    },
    async RequestAsync(method, path) {
      httpCalls.push([method, path])
      if (path === "/session") {
        sessionPolls++
        return {
          ok: true,
          status: 200,
          json: [
            { id: "ses_main0001", tokens: { input: 100, output: 50, cache: { read: 300 + sessionPolls * 50, write: 20 } }, cost: 0.12 },
            { id: "ses_child001", parentID: "ses_main0001" },
          ],
        }
      }
      if (path === "/session/ses_main0001") {
        return {
          ok: true,
          status: 200,
          json: { id: "ses_main0001", tokens: { input: 100, output: 50, cache: { read: 300 + sessionPolls * 50, write: 20 } }, cost: 0.12 },
        }
      }
      if (path === "/session/ses_main0001/message") {
        return {
          ok: true,
          status: 200,
          json: [{ info: { role: "assistant", tokens: { input: 100, cache: { read: 300 } } } }],
        }
      }
      if (path === "/session/ses_child001") {
        return { ok: true, status: 200, json: { id: "ses_child001", tokens: { input: 50, output: 10, cache: { read: 100 } } } }
      }
      return { ok: true, status: 200, json: {} }
    },
  }
  return {
    signals,
    slots,
    panels,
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
    Disposing: { Connect() {} },
  }
}

test("window half registers bottom slot, board panel and polls snapshot", async () => {
  const rpcCalls = []
  const httpCalls = []
  const tabsOpened = []
  const ctx = makeCtx({ rpcCalls, httpCalls, tabsOpened })
  const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.ts", import.meta.url))).href
  const mod = await import(initUrl)
  assert.equal(mod.default.kind, "window")
  mod.default.setup(ctx)

  const bottom = ctx.slots.find((s) => s.at === "window.bottom")
  const panel = ctx.panels.find((p) => p.id === "board")
  assert.ok(bottom, "window.bottom slot registered")
  assert.ok(panel, "board panel registered")
  assert.ok(rpcCalls.some(([id, method]) => id === "gui" && method === "snapshot"), "snapshot RPC called")
  assert.ok(httpCalls.some(([method, path]) => method === "GET" && path === "/session"), "session GET called")
  assert.ok(timers.some((t) => t.seconds === 3), "3s cache poll")
  assert.ok(timers.some((t) => t.seconds === 5), "5s board poll")

  await new Promise((resolve) => setImmediate(resolve))
  const v = view()
  const bottomTree = bottom.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(bottomTree).some((s) => s.includes("tok · cache hit")), "cache status label rendered")

  for (const t of timers.filter((t) => t.seconds === 3)) t.callback()
  await new Promise((resolve) => setImmediate(resolve))
  const afterPollLabels = labels(bottom.render(v, { sessionId: "ses_main0001" }))
  assert.ok(afterPollLabels.some((s) => s.includes("↑")), `trend arrow rendered: ${JSON.stringify(afterPollLabels)}`)

  const tree = panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(tree).includes("Board"))
  assert.ok(labels(tree).includes("Implement G2"))
  assert.ok(labels(tree).includes("Ready") && labels(tree).includes("Working") && labels(tree).includes("Review"))

  await press(tree, "Pipeline")
  assert.ok(labels(panel.render(v, { sessionId: "ses_main0001" })).includes("Stage"))
  await press(panel.render(v, { sessionId: "ses_main0001" }), "Done")
  assert.ok(labels(panel.render(v, { sessionId: "ses_main0001" })).some((s) => s.startsWith("Done (")))

  await press(panel.render(v, { sessionId: "ses_main0001" }), "Back")
  const columns = panel.render(v, { sessionId: "ses_main0001" })
  const card = find(columns, (n) => n.kind === "box" && labels(n).includes("Implement G2"))[0]
  await card.args[0].onPress()
  const detail = panel.render(v, { sessionId: "ses_main0001" })
  assert.ok(labels(detail).includes("Related messages"))
  assert.ok(labels(detail).some((s) => s.startsWith("Open 11111111")))

  await press(detail, "Close")
  await press(bottom.render(v, { sessionId: "ses_main0001" }), labels(bottom.render(v, { sessionId: "ses_main0001" })).find((s) => s.includes("cache hit")))
  const overlay = ctx.slots.find((s) => s.at === "window.overlay")
  assert.ok(overlay, "popup overlay slot registered")
  assert.ok(labels(overlay.render(v, {})).includes("Request"))
  assert.ok(v.memos >= 5, "view.Memo used for renders")

  const before = rpcCalls.length
  for (const t of timers) t.callback()
  await new Promise((resolve) => setImmediate(resolve))
  assert.ok(rpcCalls.length > before, "poll triggers snapshot refresh")
})
