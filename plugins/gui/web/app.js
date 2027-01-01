"use strict"

// Web viewer for the board snapshot and cache-status surfaces of the Desktop GUI plugin.
// Reads the local proxy endpoints: GET /api/sessions, GET /api/sessions/<id>, POST /api/snapshot.

const AUTO_REFRESH_MS = 12000
const SESSION_POLL_MS = 15000
const CACHE_POLL_MS = 15000
const API_SESSIONS = "/api/sessions"
const MAX_CHILDREN = 8
const MAX_GETS_PER_TICK = 10

const COLUMNS = [
  { key: "ready", label: "Ready", statuses: ["ready", "queued"] },
  { key: "working", label: "Working", statuses: ["dispatching", "running", "idle"] },
  { key: "review", label: "Review", statuses: ["review", "waiting", "blocked"] },
]
const STAGES = ["ready", "working", "review", "done"]
const GOAL_ADVISORY =
  "[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work."
const DONE_STATUSES = new Set(["done", "failed", "cancelled", "stalled"])

const state = {
  sessions: [],
  sessionId: "",
  sessionError: "",
  root: "",
  goal: null,
  tasks: [],
  messages: [],
  error: "",
  mode: "columns",
  selected: null,
  detail: null,
  older: 0,
  doneOpen: false,
  lastRefresh: null,
  cacheSummary: null,
  cacheError: "",
  cachePopup: false,
}

const dom = {}

// ---------- DOM helpers (text nodes only) ----------

function el(tag, props, ...kids) {
  const node = document.createElement(tag)
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue
      if (k === "class") node.className = String(v)
      else if (k === "text") node.textContent = String(v)
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v)
      else node.setAttribute(k, String(v))
    }
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue
    if (typeof kid === "object") node.append(kid)
    else node.append(document.createTextNode(String(kid)))
  }
  return node
}

function clickable(cls, onActivate, ...kids) {
  const node = el("div", { class: cls, role: "button", tabindex: "0", onClick: onActivate }, ...kids)
  node.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      onActivate()
    }
  })
  return node
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild)
}

// ---------- formatting / snapshot helpers ----------

function shortId(id) {
  const s = String(id ?? "")
  return s.startsWith("ses_") ? s.slice(4, 12) : s.slice(0, 8)
}

function isDone(t) {
  return DONE_STATUSES.has(String(t?.status ?? ""))
}

function stageOf(t) {
  const s = String(t?.status ?? "")
  if (s === "done") return 3
  if (s === "review" || s === "waiting" || s === "blocked") return 2
  if (s === "ready" || s === "queued") return 0
  return 1
}

function glyphOf(t) {
  const s = String(t?.status ?? "")
  if (DONE_STATUSES.has(s)) return s === "done" ? "✓" : "✕"
  if (s === "review" || s === "waiting" || s === "blocked") return "◐"
  if (s === "ready" || s === "queued") return "○"
  return "●"
}

function statusClass(status) {
  const s = String(status ?? "")
  if (s === "done") return "done"
  if (s === "failed" || s === "cancelled" || s === "stalled") return "failed"
  if (s === "review" || s === "waiting" || s === "blocked") return "review"
  if (s === "ready" || s === "queued") return "ready"
  return "working"
}

function taskSessions(t) {
  const out = []
  const ids = [t?.session_id, ...(Array.isArray(t?.session_ids) ? t.session_ids : [])]
  for (const id of ids) {
    if (typeof id === "string" && id && !out.includes(id)) out.push(id)
  }
  return out
}

function taskTime(t) {
  return Number(t?.ended_at ?? t?.updated_at ?? t?.created_at ?? 0)
}

function fmtTime(ts) {
  if (!ts) return ""
  const ms = typeof ts === "number" && ts < 1e12 ? ts * 1000 : Number(ts)
  if (!Number.isFinite(ms)) return ""
  const d = new Date(ms)
  if (Number.isNaN(d.getTime())) return ""
  return d.toISOString().slice(11, 19)
}

function listText(value) {
  if (!value) return ""
  return Array.isArray(value) ? value.join(", ") : String(value)
}

function matchesTask(msg, task) {
  const body = String(msg?.body ?? msg?.text ?? "")
  const ids = taskSessions(task)
  return body.includes(String(task?.id ?? "")) || ids.includes(msg?.from) || ids.includes(msg?.to)
}

function relatedMessages(task) {
  return state.messages
    .filter((m) => matchesTask(m, task))
    .sort((a, b) => Number(b?.seq ?? 0) - Number(a?.seq ?? 0))
    .slice(0, 10)
}

function infoRows(t) {
  const wt = t?.worktree
  const wtText = typeof wt === "string" ? wt : wt?.path || wt?.branch || ""
  return [
    ["id", String(t?.id ?? "")],
    ["status", String(t?.status ?? "")],
    ["goal", t?.goal_stale === true ? "stale" : ""],
    ["agent", String(t?.agent ?? "")],
    ["attempts", String(t?.attempts ?? "")],
    ["worktree", wtText],
    ["deps", listText(t?.deps)],
    ["files", listText(t?.files_touched)],
    ["evidence", listText(t?.evidence)],
    ["last verdict", String(t?.last_verdict ?? "")],
  ].filter(([, v]) => v !== "")
}

function goalLines() {
  const g = state.goal
  if (!g || g.expanded !== true || !(Number(g.version) > 0)) return null
  const version = Math.floor(Number(g.version))
  const headline = typeof g.headline === "string" && g.headline.trim() ? g.headline : ""
  const items = (v) =>
    Array.isArray(v) ? v.filter((c) => typeof c === "string" && c.trim()).slice(0, 12).map((c) => c.slice(0, 200)) : []
  const constraints = items(g.constraints)
  const prompt = typeof g.source_prompt === "string" ? g.source_prompt.slice(0, 4000).trim() : ""
  const exp = g.expansion && typeof g.expansion === "object" ? g.expansion : {}
  const lines = [`## Goal (v${version})`]
  if (headline) lines.push(headline)
  for (const c of constraints) lines.push(`- ${c}`)
  if (prompt) lines.push(`Source prompt: ${prompt}`)
  for (const [label, list] of [
    ["Architecture", items(exp.architecture)],
    ["Non-goals", items(exp.non_goals)],
    ["Open gaps", items(exp.open_gaps)],
  ]) {
    if (list.length === 0) continue
    lines.push(`${label}:`)
    for (const item of list) lines.push(`- ${item}`)
  }
  return lines
}

// ---------- session helpers ----------

function normalizeSessions(raw) {
  if (Array.isArray(raw)) return raw
  if (raw && Array.isArray(raw.sessions)) return raw.sessions
  if (raw && Array.isArray(raw.data)) return raw.data
  return null
}

function sessionIdOf(s) {
  return String(s?.id ?? s?.sessionID ?? "")
}

function sessionTitle(s) {
  return String(s?.title ?? sessionIdOf(s))
}

function sessionDirectory(s) {
  return String(s?.directory ?? s?.worktree ?? s?.path ?? "")
}

function sessionTime(s) {
  return Number(s?.time?.updated ?? s?.time?.created ?? s?.updated ?? s?.created ?? 0)
}

function findSession(id) {
  return state.sessions.find((s) => sessionIdOf(s) === id) || null
}

function pickMostRecent(list) {
  const sorted = [...list].sort((a, b) => sessionTime(b) - sessionTime(a))
  return sorted.find((s) => !(s.parentID || s.parent_id)) || sorted[0] || null
}

// ---------- data fetching ----------

async function getJson(url) {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

async function getJsonOrNull(url) {
  try {
    return await getJson(url)
  } catch {
    return null
  }
}

async function refreshSessions() {
  try {
    const raw = await getJson(API_SESSIONS)
    const list = normalizeSessions(raw)
    if (!list) {
      if (!state.sessions.length) state.sessionError = "sessions unavailable"
      return false
    }
    state.sessionError = ""
    state.sessions = list
    const before = state.sessionId
    if (!state.sessionId || !list.some((s) => sessionIdOf(s) === state.sessionId)) {
      const pick = pickMostRecent(list)
      if (pick) state.sessionId = sessionIdOf(pick)
    }
    return state.sessionId !== before
  } catch (e) {
    state.sessionError = String(e && e.message ? e.message : e)
    return false
  }
}

async function refreshSnapshot() {
  try {
    const res = await fetch("/api/snapshot", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sessionID: state.sessionId }),
    })
    if (!res.ok) {
      state.error = `HTTP ${res.status}`
      render()
      return
    }
    const payload = await res.json()
    if (payload && payload.ok === false) {
      state.error = String(payload.error || `HTTP ${payload.status ?? 0}`)
      render()
      return
    }
    let data = payload
    if (payload && typeof payload === "object") {
      if (payload.snapshot && typeof payload.snapshot === "object") data = payload.snapshot
      else if (payload.data && typeof payload.data === "object") data = payload.data
      else if (payload.json && typeof payload.json === "object") data = payload.json
    }
    if (!data || typeof data !== "object") data = {}
    state.root = String(data.root ?? "")
    state.goal = data.goal ?? null
    state.tasks = Array.isArray(data.tasks) ? data.tasks : []
    state.messages = Array.isArray(data.messages) ? data.messages : []
    state.error = ""
    state.lastRefresh = new Date()
  } catch (e) {
    state.error = String(e && e.message ? e.message : e)
  }
  render()
}

// ---------- cache summary (mirrors cache-status.ts) ----------

function num(v) {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

function fmtTokens(n) {
  const v =
    Math.abs(n) >= 1e6
      ? `${(n / 1e6).toFixed(1)}M`
      : Math.abs(n) >= 1e3
        ? `${(n / 1e3).toFixed(1)}K`
        : String(Math.round(n))
  return v.replace(/\.0([KM])$/, "$1")
}

function ratio(read, input) {
  const total = read + input
  return total > 0 ? (read / total) * 100 : null
}

function fmtPct(v) {
  return v == null ? "--" : `${v.toFixed(0)}%`
}

function arrow(now, before) {
  if (now == null || before == null || Math.abs(now - before) < 0.2) return ""
  return now > before ? "↑" : "↓"
}

function tokens(info) {
  const t = info?.tokens ?? {}
  return {
    input: num(t.input),
    output: num(t.output),
    reasoning: num(t.reasoning),
    read: num(t.cache?.read ?? t.cacheRead),
    write: num(t.cache?.write ?? t.cacheWrite),
  }
}

function totalOf(t) {
  return t.input + t.output + t.reasoning + t.read + t.write
}

async function fetchCacheSummary() {
  let budget = MAX_GETS_PER_TICK
  const bounded = (path) => {
    if (budget <= 0) return Promise.resolve(null)
    budget--
    return getJsonOrNull(path)
  }

  const raw = await bounded(API_SESSIONS)
  const sessions = normalizeSessions(raw)
  if (!sessions) return null
  const main =
    (state.sessionId && sessions.find((s) => sessionIdOf(s) === state.sessionId)) ||
    sessions.find((s) => !(s.parentID || s.parent_id)) ||
    sessions[0]
  if (!main) return null

  const mainId = sessionIdOf(main)
  const mainInfo = (await bounded(`${API_SESSIONS}/${encodeURIComponent(mainId)}`)) || main
  const mt = tokens(mainInfo)
  const sessionHit = ratio(mt.read, mt.input)
  // shortcut: reqHit uses main session tokens, no transcript GET; upgrade if the host exposes a last-request summary.
  const reqHit = sessionHit

  const children = sessions
    .filter((s) => (s.parentID ?? s.parent_id) === mainId)
    .slice(0, MAX_CHILDREN)
  const details = await Promise.allSettled(
    children.map((c) => bounded(`${API_SESSIONS}/${encodeURIComponent(sessionIdOf(c))}`)),
  )
  let subRead = 0
  let subInput = 0
  let subTokens = 0
  let reading = 0
  for (const r of details) {
    if (r.status !== "fulfilled" || !r.value) continue
    reading++
    const t = tokens(r.value)
    subRead += t.read
    subInput += t.input
    subTokens += totalOf(t)
  }
  const subsHit = reading > 0 ? ratio(subRead, subInput) : null
  const totalTokens = totalOf(mt) + subTokens
  const cacheReadTotal = mt.read + subRead
  const cacheWriteTotal =
    mt.write +
    details.reduce((sum, r) => {
      if (r.status !== "fulfilled" || !r.value) return sum
      return sum + tokens(r.value).write
    }, 0)
  const totalHit = ratio(cacheReadTotal, mt.input + subInput)
  const savedCost = num(mainInfo?.cost) > 0 ? num(mainInfo.cost) : null
  const prev = state.cacheSummary

  return {
    reqHit,
    sessionHit,
    subsHit,
    subsCount: reading,
    totalHit,
    totalTokens,
    cacheReadTotal,
    cacheWriteTotal,
    savedCost,
    trend: {
      req: arrow(reqHit, prev?.reqHit ?? null),
      session: arrow(sessionHit, prev?.sessionHit ?? null),
      subs: arrow(subsHit, prev?.subsHit ?? null),
      total: arrow(totalHit, prev?.totalHit ?? null),
    },
  }
}

function cacheLabel(s) {
  if (!s) return "cache status: unavailable"
  const total = fmtTokens(s.totalTokens)
  const hit = fmtPct(s.totalHit)
  const req = s.reqHit != null ? ` (${fmtPct(s.reqHit)}${s.trend.req})` : ""
  return `${total} tok · cache hit ${hit}${s.trend.total}${req}`
}

async function refreshCache() {
  try {
    const summary = await fetchCacheSummary()
    state.cacheSummary = summary
    state.cacheError = summary ? "" : "cache status: unavailable"
  } catch (e) {
    state.cacheSummary = null
    state.cacheError = String(e && e.message ? e.message : e)
  }
  render()
}

// ---------- shell ----------

function buildShell() {
  const app = document.getElementById("app")
  clear(app)

  dom.root = el("span", { class: "root" })
  dom.sessionTag = el("span", { class: "mono dim small" })
  dom.refreshTag = el("span", { class: "dim small" })
  dom.btnColumns = el("button", { class: "btn", type: "button", text: "Columns", onClick: () => setMode("columns") })
  dom.btnPipeline = el("button", { class: "btn", type: "button", text: "Pipeline", onClick: () => setMode("pipeline") })
  dom.btnDone = el("button", { class: "btn", type: "button", text: "Done", onClick: toggleDone })
  dom.cacheBtn = el("button", {
    class: "btn ghost",
    type: "button",
    text: "cache status: unavailable",
    onClick: () => {
      state.cachePopup = !state.cachePopup
      render()
    },
  })
  dom.cacheErrorTag = el("span", { class: "cache-error" })

  const header = el(
    "div",
    { class: "header" },
    el("span", { class: "title", text: "Board" }),
    dom.root,
    dom.sessionTag,
    dom.refreshTag,
    dom.btnColumns,
    dom.btnPipeline,
    dom.btnDone,
    dom.cacheBtn,
    dom.cacheErrorTag,
  )

  dom.select = el("select", { "aria-label": "Session" })
  dom.select.addEventListener("change", () => {
    state.sessionId = dom.select.value
    state.selected = null
    state.detail = null
    state.cacheSummary = null
    state.older = 0
    void refreshSnapshot()
    void refreshCache()
  })
  dom.picker = el(
    "div",
    { class: "picker" },
    el("label", { for: "session-select", text: "Session" }),
    dom.select,
  )
  dom.select.id = "session-select"

  dom.goalBox = el("div", { class: "goal" })
  dom.errorBox = el("div", { class: "error-line" })
  dom.mainBox = el("div", { class: "main" })
  dom.overlayBox = el("div")
  dom.cachePopupBox = el("div")

  app.append(header, dom.picker, dom.goalBox, dom.errorBox, dom.mainBox, dom.overlayBox, dom.cachePopupBox)
}

function setMode(mode) {
  state.mode = mode
  if (mode !== "done") state.doneOpen = false
  render()
}

function toggleDone() {
  if (state.mode === "done") {
    state.mode = "columns"
    state.doneOpen = false
  } else {
    state.mode = "done"
    state.doneOpen = true
  }
  render()
}

function openTask(id) {
  state.selected = String(id ?? "")
  state.detail = null
  render()
}

function openMessage(m) {
  state.detail = m
  state.selected = null
  render()
}

function closePopup() {
  state.selected = null
  state.detail = null
  render()
}

// ---------- rendering ----------

function renderHeader() {
  dom.root.textContent = state.root || "no board"
  dom.sessionTag.textContent = shortId(state.sessionId)
  dom.refreshTag.textContent = state.lastRefresh ? `updated ${state.lastRefresh.toTimeString().slice(0, 8)}` : ""
  dom.btnColumns.className = `btn${state.mode === "columns" ? " active" : ""}`
  dom.btnPipeline.className = `btn${state.mode === "pipeline" ? " active" : ""}`
  dom.btnDone.className = `btn${state.mode === "done" ? " active" : ""}`
  dom.btnDone.textContent = state.doneOpen ? "Back" : "Done"
  dom.cacheBtn.textContent = cacheLabel(state.cacheSummary)
  dom.cacheErrorTag.textContent = state.cacheError
}

let pickerSig = null

function renderPicker() {
  const sig =
    state.sessions.map((s) => `${sessionIdOf(s)}\u0000${sessionTitle(s)}`).join("\u0001") +
    `\u0002${state.sessionError}`
  if (sig !== pickerSig) {
    pickerSig = sig
    clear(dom.select)
    for (const s of state.sessions) {
      const id = sessionIdOf(s)
      const opt = el("option", { value: id, text: `${sessionTitle(s)} · ${shortId(id)}` })
      dom.select.append(opt)
    }
    if (state.sessionError) {
      dom.select.append(el("option", { value: "", text: state.sessionError, disabled: "disabled" }))
    }
  }
  if (state.sessionId) dom.select.value = state.sessionId
}

function renderGoal() {
  clear(dom.goalBox)
  const lines = goalLines()
  if (!lines) {
    dom.goalBox.className = "goal warn"
    dom.goalBox.append(el("span", { text: GOAL_ADVISORY }))
    return
  }
  dom.goalBox.className = "goal"
  lines.forEach((line, i) => {
    const cls = i === 0 ? "goal-head" : line.startsWith("- ") ? "goal-constraint" : "goal-headline"
    dom.goalBox.append(el("div", { class: cls, text: line }))
  })
}

function renderError() {
  const parts = [state.error, state.sessionError].filter(Boolean)
  dom.errorBox.textContent = parts.join(" · ")
  dom.errorBox.style.display = parts.length ? "" : "none"
}

function taskCard(t) {
  const status = String(t?.status ?? "")
  const title = String(t?.title ?? t?.id ?? "")
  return clickable(
    "task-card",
    () => openTask(t?.id),
    el(
      "div",
      { class: "card-row" },
      el("span", { class: `glyph ${statusClass(status)}`, text: glyphOf(t) }),
      el("span", { class: "card-title", text: title }),
      t?.goal_stale === true ? el("span", { class: "badge stale", text: "stale" }) : null,
      el("span", { class: "mono dim small", text: shortId(t?.id) }),
    ),
    el(
      "div",
      { class: "card-row" },
      el("span", { class: "dim small", text: String(t?.agent ?? "") }),
      el("span", { class: "dim small", text: t?.attempts ? `#${t.attempts}` : "" }),
      el("span", { class: "dim small status-label", text: status }),
    ),
    el("div", { class: `status-bar ${statusClass(status)}` }),
  )
}

function renderColumns() {
  return el(
    "div",
    { class: "columns" },
    COLUMNS.map((col) => {
      const items = state.tasks.filter((t) => col.statuses.includes(String(t?.status)))
      return el(
        "div",
        { class: "column", "data-column": col.key },
        el(
          "div",
          { class: "column-head" },
          el("span", { class: "label", text: col.label }),
          el("span", { class: "count", text: String(items.length) }),
        ),
        items.map((t) => taskCard(t)),
      )
    }),
  )
}

function renderPipeline() {
  const done = state.tasks.filter(isDone).sort((a, b) => taskTime(b) - taskTime(a))
  const active = state.tasks.filter((t) => !isDone(t))
  const limit = 50 + state.older
  const rows = [...active, ...done].slice(0, limit)
  const total = active.length + done.length

  const nodes = [
    el(
      "div",
      { class: "pipeline-head" },
      el("span", { class: "p-task", text: "Task" }),
      el("span", { class: "p-agent", text: "Agent" }),
      el("span", { class: "p-stage", text: "Stage" }),
    ),
  ]
  for (const t of rows) {
    const stage = stageOf(t)
    const currentStatus = String(t?.status ?? "")
    const currentCls = statusClass(currentStatus)
    nodes.append(
      clickable(
        "pipeline-row",
        () => openTask(t?.id),
        el(
          "div",
          { class: "p-task" },
          el("span", { class: `glyph ${currentCls}`, text: glyphOf(t) }),
          el("span", { class: "p-title", text: String(t?.title ?? t?.id ?? "") }),
          t?.goal_stale === true ? el("span", { class: "badge stale", text: "stale" }) : null,
        ),
        el("div", { class: "p-agent", text: String(t?.agent ?? "") }),
        el(
          "div",
          { class: "p-stage" },
          STAGES.map((s, i) => {
            const cls = ["stage-glyph"]
            if (i <= stage) cls.push("on")
            if (s === STAGES[stage]) cls.push("current", currentCls)
            return el("span", { class: cls.join(" "), text: i <= stage ? "›" : "·" })
          }),
        ),
      ),
    )
  }
  if (rows.length < total) {
    nodes.append(
      el(
        "div",
        { class: "pipeline-row" },
        el("button", {
          class: "btn ghost",
          type: "button",
          text: "Load older",
          onClick: () => {
            state.older += 50
            render()
          },
        }),
      ),
    )
  }
  return el("div", { class: "pipeline" }, nodes)
}

function renderDone() {
  const done = state.tasks
    .filter(isDone)
    .sort((a, b) => taskTime(b) - taskTime(a))
    .slice(0, 50)
  return el(
    "div",
    { class: "done-view" },
    el(
      "div",
      { class: "done-head" },
      el("span", { text: `Done (${done.length})` }),
      el("button", {
        class: "btn ghost",
        type: "button",
        text: "Back to board",
        onClick: () => setMode("columns"),
      }),
    ),
    done.map((t) =>
      clickable(
        "done-row",
        () => openTask(t?.id),
        el("span", { class: `glyph ${statusClass(t?.status)}`, text: glyphOf(t) }),
        el("span", { class: "d-title", text: String(t?.title ?? t?.id ?? "") }),
        t?.goal_stale === true ? el("span", { class: "badge stale", text: "stale" }) : null,
        el("span", { class: "d-status", text: String(t?.status ?? "") }),
        el("span", { class: "d-time", text: fmtTime(t?.ended_at ?? t?.updated_at) }),
      ),
    ),
  )
}

function renderMessages() {
  const msgs = [...state.messages]
    .sort((a, b) => Number(b?.seq ?? 0) - Number(a?.seq ?? 0))
    .slice(0, 12)
  if (msgs.length === 0) return null
  return el(
    "div",
    { class: "messages" },
    el("div", { class: "section-title", text: "Messages" }),
    msgs.map((m) =>
      clickable(
        "msg-card",
        () => openMessage(m),
        el(
          "div",
          { class: "msg-meta" },
          el("span", { class: "msg-type", text: String(m?.type ?? "").toUpperCase() }),
          el("span", { class: "msg-route", text: `${String(m?.from ?? "")} › ${String(m?.to ?? "")}` }),
          el("span", { class: "d-time", text: fmtTime(m?.ts ?? m?.time?.created) }),
        ),
        el("div", { class: "msg-body", text: String(m?.body ?? m?.text ?? "") }),
      ),
    ),
  )
}

function renderMain() {
  clear(dom.mainBox)
  if (state.mode === "columns") dom.mainBox.append(renderColumns())
  else if (state.mode === "pipeline") dom.mainBox.append(renderPipeline())
  else dom.mainBox.append(renderDone())
  const messages = renderMessages()
  if (messages) dom.mainBox.append(messages)
}

function sessionLink(id, labelPrefix) {
  const dir = sessionDirectory(findSession(id) || {})
  const text = `${labelPrefix || "Open"} ${shortId(id)}${labelPrefix === "Open" ? ` · ${id}` : ""}${dir ? ` · ${dir}` : ""}`
  return el("a", { class: "session-link", href: "/", text, title: "Open in OpenCode web" })
}

function renderDetail() {
  clear(dom.overlayBox)
  if (!state.selected && !state.detail) return
  const task = state.selected ? state.tasks.find((t) => String(t?.id) === state.selected) : null
  const msg = state.detail
  const rows = []

  if (task) {
    rows.push(
      el(
        "div",
        { class: "frame-head" },
        el("span", { class: "frame-title", text: String(task?.title ?? task?.id ?? "Task") }),
        el("button", { class: "btn ghost", type: "button", text: "Close", onClick: closePopup }),
      ),
    )
    for (const [label, value] of infoRows(task)) {
      rows.push(
        el(
          "div",
          { class: "info-row" },
          el("span", { class: "info-label", text: label }),
          el("span", { class: "info-value", text: value }),
        ),
      )
    }
    const sessions = taskSessions(task)
    if (sessions.length) {
      rows.push(el("div", { class: "subhead", text: "Sessions" }))
      for (const id of sessions) rows.push(sessionLink(id, "Open"))
    }
    const related = relatedMessages(task)
    rows.push(el("div", { class: "subhead", text: "Related messages" }))
    if (related.length === 0) {
      rows.push(el("div", { class: "dim small", text: "No messages" }))
    } else {
      for (const m of related) {
        rows.push(
          clickable(
            "detail-msg",
            () => openMessage(m),
            el("span", {
              class: "dim small",
              text: `${String(m?.type ?? "")} · ${String(m?.from ?? "")} › ${String(m?.to ?? "")}`,
            }),
            el("div", { class: "msg-body", text: String(m?.body ?? m?.text ?? "") }),
          ),
        )
      }
    }
  } else if (msg) {
    rows.push(
      el(
        "div",
        { class: "frame-head" },
        el("span", {
          class: "frame-title",
          text: `${String(msg?.type ?? "")} · ${String(msg?.from ?? "")} › ${String(msg?.to ?? "")}`,
        }),
        el("button", { class: "btn ghost", type: "button", text: "Close", onClick: closePopup }),
      ),
    )
    rows.push(el("div", { class: "msg-body full", text: String(msg?.body ?? msg?.text ?? "") }))
    const ids = [msg?.from, msg?.to].filter(
      (id) => typeof id === "string" && id.startsWith("ses_"),
    )
    const unique = []
    for (const id of ids) if (!unique.includes(id)) unique.push(id)
    if (unique.length) {
      rows.push(el("div", { class: "subhead", text: "Sessions" }))
      for (const id of unique) rows.push(sessionLink(id, "Open"))
    }
  }

  const frame = el("div", { class: "frame" }, rows)
  frame.addEventListener("click", (e) => e.stopPropagation())
  const overlay = el("div", { class: "overlay", onClick: closePopup }, frame)
  dom.overlayBox.append(overlay)
}

function cacheRow(label, value, extraCls) {
  return el(
    "div",
    { class: "cache-row" },
    el("span", { class: "cache-label", text: label }),
    el("span", { class: `cache-value${extraCls ? ` ${extraCls}` : ""}`, text: value }),
  )
}

function renderCachePopup() {
  clear(dom.cachePopupBox)
  const s = state.cacheSummary
  if (!state.cachePopup || !s) return
  const rows = [
    el(
      "div",
      { class: "cache-head" },
      el("span", { class: "cache-title", text: `${fmtPct(s.totalHit)} · ${fmtTokens(s.totalTokens)} tok` }),
      el("button", {
        class: "btn ghost",
        type: "button",
        text: "Close",
        onClick: () => {
          state.cachePopup = false
          render()
        },
      }),
    ),
    cacheRow("Request", `${fmtPct(s.reqHit)}${s.trend.req}`),
    cacheRow("Session total", `${fmtPct(s.sessionHit)}${s.trend.session}`),
    el("div", { class: "cache-divider" }),
    cacheRow("Subagents", `${s.subsCount ? fmtPct(s.subsHit) : "--"}${s.trend.subs} (${s.subsCount})`),
    el("div", { class: "cache-divider" }),
    cacheRow("Total", `${fmtPct(s.totalHit)}${s.trend.total} · ${fmtTokens(s.totalTokens)} tok`),
    cacheRow("Cache read", `${fmtTokens(s.cacheReadTotal)} tok`),
  ]
  if (s.cacheWriteTotal > 0) rows.push(cacheRow("Cache write", `${fmtTokens(s.cacheWriteTotal)} tok`))
  if (s.savedCost != null) {
    rows.push(el("div", { class: "cache-divider" }))
    rows.push(cacheRow("Saved", `$${s.savedCost.toFixed(2)}`, "saved"))
  }
  const frame = el("div", { class: "cache-frame" }, rows)
  frame.addEventListener("click", (e) => e.stopPropagation())
  const overlay = el("div", {
    class: "cache-overlay",
    onClick: () => {
      state.cachePopup = false
      render()
    },
  })
  dom.cachePopupBox.append(overlay, frame)
}

function render() {
  if (!dom.root) return
  try {
    renderHeader()
    renderPicker()
    renderGoal()
    renderError()
    renderMain()
    renderDetail()
    renderCachePopup()
  } catch (e) {
    if (dom.errorBox) {
      dom.errorBox.style.display = ""
      dom.errorBox.textContent = `render error: ${String(e && e.message ? e.message : e)}`
    }
  }
}

// ---------- polling loop ----------

function loop(fn, ms) {
  const run = async () => {
    try {
      await fn()
    } catch {
      // fn reports errors into state; keep polling
    }
    setTimeout(run, ms)
  }
  setTimeout(run, ms)
}

async function start() {
  buildShell()
  render()
  const changed = await refreshSessions()
  render()
  await refreshSnapshot()
  await refreshCache()
  if (changed) render()
  // keep snapshot cadence aligned to the desktop AUTO_REFRESH_SECONDS
  loop(refreshSnapshot, AUTO_REFRESH_MS)
  loop(async () => {
    const picked = await refreshSessions()
    if (picked) await refreshSnapshot()
    else render()
  }, SESSION_POLL_MS)
  loop(refreshCache, CACHE_POLL_MS)
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start)
  else start()
}
