import * as ui from "@opencode/ui"

const AUTO_REFRESH_SECONDS = 12
const COLUMNS = [
  { key: "ready", label: "Ready", statuses: ["ready", "queued"] },
  { key: "working", label: "Working", statuses: ["dispatching", "running", "idle"] },
  { key: "review", label: "Review", statuses: ["review", "waiting", "blocked"] },
] as const
const STAGES = ["ready", "working", "review", "done"]
const GOAL_ADVISORY =
  "[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work."

const DONE_STATUSES = new Set(["done", "failed", "cancelled", "stalled"])
const COLORS = {
  ready: "#7f7f7f",
  working: "#3b82f6",
  review: "#f59e0b",
  done: "#22c55e",
  failed: "#ef4444",
}

type Mode = "columns" | "pipeline" | "done"

const state = {
  root: "",
  goal: null as any,
  tasks: [] as any[],
  messages: [] as any[],
  error: "",
  mode: "columns" as Mode,
  selected: null as string | null,
  detail: null as any,
  older: 0,
  doneOpen: false,
}

let signal: any = null
let disposed = false
let cancelTimer: any = null

function same(a: any, b: any): boolean {
  return a === b || JSON.stringify(a) === JSON.stringify(b)
}

function set(patch: Partial<typeof state>) {
  if (disposed) return
  let changed = false
  for (const [k, v] of Object.entries(patch)) {
    if (same((state as any)[k], v)) continue
    ;(state as any)[k] = v
    changed = true
  }
  if (changed) signal?.Fire()
}

function shortId(id: any): string {
  return String(id ?? "").startsWith("ses_") ? String(id).slice(4, 12) : String(id ?? "").slice(0, 8)
}

function isDone(t: any): boolean {
  return DONE_STATUSES.has(String(t?.status ?? ""))
}

function stageOf(t: any): number {
  const s = String(t?.status ?? "")
  if (s === "done") return 3
  if (s === "review" || s === "waiting" || s === "blocked") return 2
  if (s === "ready" || s === "queued") return 0
  return 1
}

function glyphOf(t: any): string {
  const s = String(t?.status ?? "")
  if (DONE_STATUSES.has(s)) return s === "done" ? "✓" : "✕"
  if (s === "review" || s === "waiting" || s === "blocked") return "◐"
  if (s === "ready" || s === "queued") return "○"
  return "●"
}

function statusColor(status: string) {
  if (status === "done") return ui.hex(COLORS.done)
  if (status === "failed" || status === "cancelled" || status === "stalled") return ui.hex(COLORS.failed)
  if (status === "review" || status === "waiting" || status === "blocked") return ui.hex(COLORS.review)
  if (status === "ready" || status === "queued") return ui.hex(COLORS.ready)
  return ui.hex(COLORS.working)
}

function taskSessions(t: any): string[] {
  const out: string[] = []
  for (const id of [t?.session_id, ...(Array.isArray(t?.session_ids) ? t.session_ids : [])]) {
    if (typeof id === "string" && id && !out.includes(id)) out.push(id)
  }
  return out
}

function taskTime(t: any): number {
  return Number(t?.ended_at ?? t?.updated_at ?? t?.created_at ?? 0)
}

function fmtTime(ts: any): string {
  if (!ts) return ""
  const ms = typeof ts === "number" && ts < 1e12 ? ts * 1000 : Number(ts)
  if (!Number.isFinite(ms)) return ""
  return new Date(ms).toISOString().slice(11, 19)
}

function listText(value: any): string {
  if (!value) return ""
  return Array.isArray(value) ? value.join(", ") : String(value)
}

function matchesTask(msg: any, task: any): boolean {
  const body = String(msg?.body ?? msg?.text ?? "")
  const ids = taskSessions(task)
  return body.includes(String(task?.id ?? "")) || ids.includes(msg?.from) || ids.includes(msg?.to)
}

function relatedMessages(task: any) {
  return state.messages
    .filter((m) => matchesTask(m, task))
    .sort((a, b) => Number(b?.seq ?? 0) - Number(a?.seq ?? 0))
    .slice(0, 10)
}

function infoRows(t: any): [string, string][] {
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
  ].filter(([, v]) => v !== "") as [string, string][]
}

function staleBadge() {
  return ui.text("stale", { size: 9, color: "status-warning", weight: "semibold" })
}

function goalSection() {
  const g = state.goal
  if (!g || g.expanded !== true || !(Number(g.version) > 0)) {
    return ui.row({ px: 10, py: 4, border: "border-weak" }, [
      ui.text(GOAL_ADVISORY, { size: 10, color: "status-warning", wrap: true }),
    ])
  }
  const version = Math.floor(Number(g.version))
  const headline = typeof g.headline === "string" && g.headline.trim() ? g.headline : ""
  const constraints = Array.isArray(g.constraints)
    ? g.constraints.filter((c: any) => typeof c === "string" && c.trim()).slice(0, 12)
    : []
  const lines = [`## Goal (v${version})`]
  if (headline) lines.push(headline)
  for (const c of constraints) lines.push(`- ${c}`)
  return ui.col({ px: 10, py: 6, gap: 2, border: "border-weak" },
    lines.map((line, i) => ui.text(line, {
      size: i === 0 ? 10 : 11,
      color: i === 0 ? "text-weaker" : "text-strong",
      wrap: true,
    })))
}

function taskCard(view: any, t: any) {
  const status = String(t?.status ?? "")
  const title = String(t?.title ?? t?.id ?? "")
  return ui.box(
    {
      key: String(t?.id ?? title),
      fill: "surface-1",
      border: "border-weak",
      radius: 6,
      px: 10,
      py: 7,
      gap: 3,
      cursor: "pointer",
      onPress: view.Handler(() => set({ selected: String(t?.id ?? ""), detail: null })),
    },
    [
      ui.row({ gap: 6, align: "center" }, [
        ui.text(glyphOf(t), { size: 11, color: statusColor(status) }),
        ui.text(title, { size: 12, weight: "medium", color: "text-strong", truncate: true, grow: 1 }),
        ...(t?.goal_stale === true ? [staleBadge()] : []),
        ui.text("{1}", shortId(t?.id), { size: 10, color: "text-weaker", mono: true }),
      ]),
      ui.row({ gap: 6 }, [
        ui.text(String(t?.agent ?? ""), { size: 10, color: "text-weak", truncate: true, grow: 1 }),
        ui.text("{1}", t?.attempts ? `#${t.attempts}` : "", { size: 10, color: "text-weaker" }),
      ]),
      ui.box({ h: 2, fill: statusColor(status) }),
    ],
  )
}

function column(view: any, col: (typeof COLUMNS)[number]) {
  const items = state.tasks.filter((t) => col.statuses.includes(String(t?.status)))
  return ui.col({ key: col.key, grow: 1, minW: 180, gap: 6, scrollY: true }, [
    ui.row({ gap: 6, align: "center", pb: 4 }, [
      ui.text(col.label, { size: 11, weight: "semibold", color: "text-base" }),
      ui.text("{1}", items.length, { size: 11, color: "text-weaker" }),
    ]),
    ...items.map((t) => taskCard(view, t)),
  ])
}

function pipeline(view: any) {
  const done = state.tasks.filter(isDone).sort((a, b) => taskTime(b) - taskTime(a))
  const active = state.tasks.filter((t) => !isDone(t))
  const limit = 50 + state.older
  const rows = [...active, ...done].slice(0, limit)
  const header = ui.row({ gap: 8, px: 10, py: 5, border: "border-weak" }, [
    ui.text("Task", { size: 10, weight: "semibold", color: "text-weak", grow: 2 }),
    ui.text("Agent", { size: 10, weight: "semibold", color: "text-weak", grow: 1 }),
    ui.text("Stage", { size: 10, weight: "semibold", color: "text-weak", grow: 1 }),
  ])
  return ui.col({ gap: 0, scrollY: true }, [
    header,
    ...rows.map((t) => {
      const stage = stageOf(t)
      const current = statusColor(String(t?.status ?? ""))
      return ui.row(
        {
          key: String(t?.id ?? ""),
          gap: 8,
          px: 10,
          py: 6,
          border: "border-weak",
          cursor: "pointer",
          onPress: view.Handler(() => set({ selected: String(t?.id ?? ""), detail: null })),
        },
        [
          ui.row({ gap: 6, grow: 2, align: "center" }, [
            ui.text(glyphOf(t), { size: 11, color: current }),
            ui.text(String(t?.title ?? t?.id ?? ""), { size: 11, color: "text-strong", truncate: true }),
            ...(t?.goal_stale === true ? [staleBadge()] : []),
          ]),
          ui.text(String(t?.agent ?? ""), { size: 10, color: "text-weak", grow: 1, truncate: true }),
          ui.row({ gap: 4, grow: 1, align: "center" }, [
            ...STAGES.map((s, i) =>
              ui.text(i <= stage ? "›" : "·", {
                size: 12,
                color: s === STAGES[stage] ? current : "text-weaker",
              }),
            ),
          ]),
        ],
      )
    }),
    rows.length < active.length + done.length
      ? ui.row({ px: 10, py: 6 }, [
          ui.button({
            text: "Load older",
            variant: "ghost",
            onPress: view.Handler(() => set({ older: state.older + 50 })),
          }),
        ])
      : ui.spacer(),
  ])
}

function doneView(view: any) {
  const done = state.tasks.filter(isDone).sort((a, b) => taskTime(b) - taskTime(a)).slice(0, 50)
  return ui.col({ gap: 6, scrollY: true, px: 8, py: 6 }, [
    ui.row({ gap: 8, align: "center" }, [
      ui.text("Done ({1})", done.length, { size: 11, weight: "semibold", color: "text-base" }),
      ui.button({
        text: "Back to board",
        variant: "ghost",
        onPress: view.Handler(() => set({ mode: "columns" })),
      }),
    ]),
    ...done.map((t) =>
      ui.row(
        {
          key: String(t?.id ?? ""),
          gap: 8,
          px: 8,
          py: 6,
          fill: "surface-1",
          radius: 6,
          cursor: "pointer",
          onPress: view.Handler(() => set({ selected: String(t?.id ?? ""), detail: null })),
        },
        [
          ui.text(glyphOf(t), { size: 11, color: statusColor(String(t?.status ?? "")) }),
          ui.text(String(t?.title ?? t?.id ?? ""), { size: 11, color: "text-strong", grow: 1, truncate: true }),
          ...(t?.goal_stale === true ? [staleBadge()] : []),
          ui.text(String(t?.status ?? ""), { size: 10, color: "text-weak" }),
          ui.text(fmtTime(t?.ended_at ?? t?.updated_at), { size: 10, color: "text-weaker" }),
        ],
      ),
    ),
  ])
}

function messagesSection(view: any) {
  const msgs = [...state.messages]
    .sort((a, b) => Number(b?.seq ?? 0) - Number(a?.seq ?? 0))
    .slice(0, 12)
  if (msgs.length === 0) return null
  return ui.col({ gap: 4, px: 8, py: 6, border: "border-weak" }, [
    ui.text("Messages", { size: 11, weight: "semibold", color: "text-base" }),
    ...msgs.map((m) =>
      ui.col(
        {
          key: String(m?.id ?? m?.seq ?? ""),
          gap: 2,
          px: 8,
          py: 5,
          fill: "surface-1",
          radius: 5,
          cursor: "pointer",
          onPress: view.Handler(() => set({ detail: m, selected: null })),
        },
        [
          ui.row({ gap: 6 }, [
            ui.text(String(m?.type ?? "").toUpperCase(), { size: 10, weight: "semibold", color: "text-weak" }),
            ui.text("{1} › {2}", String(m?.from ?? ""), String(m?.to ?? ""), {
              size: 10,
              color: "text-weaker",
              grow: 1,
            }),
            ui.text(fmtTime(m?.ts ?? m?.time?.created), { size: 10, color: "text-weaker" }),
          ]),
          ui.text(String(m?.body ?? m?.text ?? ""), { size: 11, color: "text-base", maxLines: 2, truncate: true }),
        ],
      ),
    ),
  ])
}

function popup(view: any, tabs: any, props: any) {
  if (!state.selected && !state.detail) return null
  const close = view.Handler(() => set({ selected: null, detail: null }))
  const task = state.selected ? state.tasks.find((t) => String(t?.id) === state.selected) : null
  const msg = state.detail
  const openSession = (id: string) =>
    view.Handler(async () => {
      await tabs?.Open?.({ sessionId: id, directory: props?.directory })
      set({ selected: null, detail: null })
    })

  const rows: any[] = []
  if (task) {
    rows.push(ui.row({ justify: "between", align: "center", pb: 6 }, [
      ui.text(String(task?.title ?? task?.id ?? "Task"), { size: 13, weight: "semibold", color: "text-strong" }),
      ui.button({ text: "Close", variant: "ghost", onPress: close }),
    ]))
    for (const [label, value] of infoRows(task)) {
      rows.push(ui.row({ gap: 8, py: 2 }, [
        ui.text(label, { size: 10, color: "text-weaker", w: 90 }),
        ui.text(value, { size: 11, color: "text-base", grow: 1, wrap: true }),
      ]))
    }
    const sessions = taskSessions(task)
    if (sessions.length) {
      rows.push(ui.text("Sessions", { size: 10, weight: "semibold", color: "text-weak", pt: 6 }))
      for (const id of sessions) {
        rows.push(ui.button({ text: `Open ${shortId(id)} · ${id}`, variant: "ghost", onPress: openSession(id) }))
      }
    }
    const related = relatedMessages(task)
    rows.push(ui.text("Related messages", { size: 10, weight: "semibold", color: "text-weak", pt: 6 }))
    if (related.length === 0) {
      rows.push(ui.text("No messages", { size: 11, color: "text-weaker" }))
    } else {
      for (const m of related) {
        rows.push(
          ui.col(
            {
              key: String(m?.id ?? m?.seq ?? ""),
              gap: 2,
              py: 4,
              cursor: "pointer",
              onPress: view.Handler(() => set({ detail: m, selected: null })),
            },
            [
              ui.text("{1} · {2} › {3}", String(m?.type ?? ""), String(m?.from ?? ""), String(m?.to ?? ""), {
                size: 10,
                color: "text-weak",
              }),
              ui.text(String(m?.body ?? m?.text ?? ""), { size: 11, color: "text-base", maxLines: 3 }),
            ],
          ),
        )
      }
    }
  } else if (msg) {
    rows.push(ui.row({ justify: "between", align: "center", pb: 6 }, [
      ui.text("{1} · {2} › {3}", String(msg?.type ?? ""), String(msg?.from ?? ""), String(msg?.to ?? ""), {
        size: 12,
        weight: "semibold",
        color: "text-strong",
      }),
      ui.button({ text: "Close", variant: "ghost", onPress: close }),
    ]))
    rows.push(ui.text(String(msg?.body ?? msg?.text ?? ""), { size: 12, color: "text-base", wrap: true, selectable: true }))
    const sessions = taskSessions({ session_id: msg?.from, session_ids: [msg?.to] }).filter(
      (id) => id.startsWith("ses_") || String(msg?.from ?? "").startsWith("ses_"),
    )
    if (sessions.length) {
      rows.push(ui.text("Sessions", { size: 10, weight: "semibold", color: "text-weak", pt: 6 }))
      for (const id of sessions) {
        rows.push(ui.button({ text: `Open ${shortId(id)}`, variant: "ghost", onPress: openSession(id) }))
      }
    }
  }

  return ui.box({ pin: { left: 0, top: 0, right: 0, bottom: 0 }, fill: "bg-base", opacity: 0.7, onPress: close }, [
    ui.frame(
      {
        pin: { left: 12, top: 12, right: 12, bottom: 12 },
        fill: "surface-1",
        border: "border-strong",
        radius: 8,
        px: 14,
        py: 12,
        gap: 3,
        scrollY: true,
      },
      rows,
    ),
  ])
}

export function installBoardPanel(ctx: any) {
  signal = ctx.CreateSignal()
  const server = ctx.GetService("Server")
  const tabs = ctx.GetService("Tabs")
  let sessionId = ""
  disposed = false
  cancelTimer = null
  ctx.Disposing?.Connect?.(() => {
    disposed = true
    cancelTimer?.cancel?.()
    cancelTimer = null
  })

  async function refresh() {
    try {
      const res = await server.RpcAsync("gui", "snapshot", { sessionID: sessionId })
      if (disposed) return
      if (!res?.ok) {
        set({ error: res?.error || `HTTP ${res?.status ?? 0}` })
        return
      }
      const data = res.json ?? {}
      set({
        root: String(data.root ?? ""),
        goal: data.goal ?? null,
        tasks: Array.isArray(data.tasks) ? data.tasks : [],
        messages: Array.isArray(data.messages) ? data.messages : [],
        error: "",
      })
    } catch (e: any) {
      if (!disposed) set({ error: String(e?.message ?? e) })
    }
  }

  function tick() {
    if (disposed) return
    cancelTimer = null
    void refresh().finally(() => {
      if (!disposed) cancelTimer = task.delay(AUTO_REFRESH_SECONDS, tick)
    })
  }

  ctx.AddPanel({
    id: "board",
    title: "Board",
    description: "Board tasks and messages",
    icon: "columns-3",
    order: 100,
    wide: true,
    width: 420,
    mobile: { title: "Board", order: 100, kind: "tab" },
    render(view: any, props: any) {
      return view.Memo("board", signal.Version(), () => {
        sessionId = props?.sessionId ?? ""
        return ui.frame({ direction: "col", w: "full", h: "full", fill: "bg-base" }, [
          ui.row({ gap: 8, px: 10, py: 7, align: "center", border: "border-weak" }, [
            ui.text("Board", { size: 13, weight: "semibold", color: "text-strong" }),
            ui.text(state.root || "no board", { size: 10, color: "text-weak", grow: 1, truncate: true }),
            ui.text(shortId(sessionId), { size: 10, color: "text-weaker", mono: true }),
            ui.button({
              text: "Columns",
              variant: state.mode === "columns" ? "primary" : "ghost",
              onPress: view.Handler(() => set({ mode: "columns" })),
            }),
            ui.button({
              text: "Pipeline",
              variant: state.mode === "pipeline" ? "primary" : "ghost",
              onPress: view.Handler(() => set({ mode: "pipeline" })),
            }),
            ui.button({
              text: state.doneOpen ? "Back" : "Done",
              variant: state.mode === "done" ? "primary" : "ghost",
              onPress: view.Handler(() => {
                if (state.mode === "done") set({ mode: "columns", doneOpen: false })
                else set({ mode: "done", doneOpen: true })
              }),
            }),
          ]),
          goalSection(),
          state.error ? ui.text(state.error, { size: 10, color: "status-danger", px: 10, py: 4 }) : ui.spacer({ h: 0 }),
          ui.col({ grow: 1, scrollY: true }, [
            state.mode === "columns"
              ? ui.row({ gap: 8, px: 8, py: 8, grow: 1 }, COLUMNS.map((c) => column(view, c)))
              : state.mode === "pipeline"
                ? pipeline(view)
                : doneView(view),
            messagesSection(view),
          ]),
          popup(view, tabs, props),
        ])
      })
    },
  })

  void refresh()
  if (!disposed) cancelTimer = task.delay(AUTO_REFRESH_SECONDS, tick)
}
