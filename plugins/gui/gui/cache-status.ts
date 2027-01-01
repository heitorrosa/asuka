import * as ui from "@opencode/ui"

const POLL_SECONDS = 15
const API = "/api/session"
const MAX_CHILDREN = 8
const MAX_GETS_PER_TICK = 10

type Summary = {
  reqHit: number | null
  sessionHit: number | null
  subsHit: number | null
  subsCount: number
  totalHit: number
  totalTokens: number
  cacheReadTotal: number
  cacheWriteTotal: number
  savedCost: number | null
  trend: { req: string; session: string; subs: string; total: string }
}

const state = {
  summary: null as Summary | null,
  error: "",
  popup: false,
}

let signal: any = null
let disposed = false
let cancelTimer: any = null
let sessionId = ""
let generation = 0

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

function num(v: any): number {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

function fmtTokens(n: number): string {
  const v = Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : Math.abs(n) >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : String(Math.round(n))
  return v.replace(/\.0([KM])$/, "$1")
}

function ratio(read: number, input: number): number | null {
  const total = read + input
  return total > 0 ? (read / total) * 100 : null
}

function fmtPct(v: number | null): string {
  return v == null ? "--" : `${v.toFixed(0)}%`
}

function arrow(now: number | null, before: number | null): string {
  if (now == null || before == null || Math.abs(now - before) < 0.2) return ""
  return now > before ? "↑" : "↓"
}

function tokens(info: any) {
  const t = info?.tokens ?? {}
  return {
    input: num(t.input),
    output: num(t.output),
    reasoning: num(t.reasoning),
    read: num(t.cache?.read ?? t.cacheRead),
    write: num(t.cache?.write ?? t.cacheWrite),
  }
}

function totalOf(t: { input: number; output: number; reasoning: number; read: number; write: number }): number {
  return t.input + t.output + t.reasoning + t.read + t.write
}

async function get(server: any, path: string): Promise<any> {
  try {
    const res = await server.RequestAsync("GET", path)
    return res?.ok ? res.json : null
  } catch {
    return null
  }
}

async function fetchSummary(server: any, sessionId: string): Promise<Summary | null> {
  let budget = MAX_GETS_PER_TICK
  const getBounded = (path: string): Promise<any> => {
    if (budget <= 0) return Promise.resolve(null)
    budget--
    return get(server, path)
  }

  if (!sessionId) return null
  const rawSessions = await getBounded(API)
  const sessions = Array.isArray(rawSessions) ? rawSessions : rawSessions?.data
  if (!Array.isArray(sessions)) return null
  const main = sessions.find((s: any) => s.id === sessionId)
  if (!main) return null

  const rawMain = await getBounded(`${API}/${encodeURIComponent(main.id)}`)
  const mainInfo = rawMain?.data ?? rawMain ?? main
  const mt = tokens(mainInfo)
  const sessionHit = ratio(mt.read, mt.input)
  // shortcut: reqHit uses main session tokens, no transcript GET; upgrade if the host exposes a last-request summary.
  const reqHit = sessionHit

  const children = sessions.filter((s: any) => s.parentID === main.id).slice(0, MAX_CHILDREN)
  const details = await Promise.allSettled(
    children.map((c: any) => getBounded(`${API}/${encodeURIComponent(c.id)}`)),
  )
  let subRead = 0
  let subInput = 0
  let subTokens = 0
  let reading = 0
  for (const r of details) {
    if (r.status !== "fulfilled" || !r.value) continue
    reading++
    const t = tokens(r.value?.data ?? r.value)
    subRead += t.read
    subInput += t.input
    subTokens += totalOf(t)
  }
  const subsHit = reading > 0 ? ratio(subRead, subInput) : null
  const totalTokens = totalOf(mt) + subTokens
  const cacheReadTotal = mt.read + subRead
  const cacheWriteTotal = mt.write + details.reduce((sum, r) => {
    if (r.status !== "fulfilled" || !r.value) return sum
    return sum + tokens(r.value?.data ?? r.value).write
  }, 0)
  const totalHit = ratio(cacheReadTotal, mt.input + subInput)
  const savedCost = num(mainInfo?.cost) > 0 ? num(mainInfo.cost) : null
  const prev = state.summary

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

function label(s: Summary | null): string {
  if (!s) return "cache status: unavailable"
  const total = fmtTokens(s.totalTokens)
  const hit = fmtPct(s.totalHit)
  const req = s.reqHit != null ? ` (${fmtPct(s.reqHit)}${s.trend.req})` : ""
  return `${total} tok · cache hit ${hit}${s.trend.total}${req}`
}

function popup(view: any) {
  if (!state.popup || !state.summary) return null
  const s = state.summary
  const close = view.Handler(() => set({ popup: false }))
  const rows: any[] = [
    ui.row({ justify: "between", align: "center", pb: 6 }, [
      ui.text(`${fmtPct(s.totalHit)} · ${fmtTokens(s.totalTokens)} tok`, {
        size: 13,
        weight: "semibold",
        color: "text-strong",
      }),
      ui.button({ text: "Close", variant: "ghost", onPress: close }),
    ]),
    ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Request", { size: 11, color: "text-weak" }),
      ui.text("{1}{2}", fmtPct(s.reqHit), s.trend.req, { size: 11, color: "text-base" }),
    ]),
    ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Session total", { size: 11, color: "text-weak" }),
      ui.text("{1}{2}", fmtPct(s.sessionHit), s.trend.session, { size: 11, color: "text-base" }),
    ]),
    ui.divider(),
    ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Subagents", { size: 11, color: "text-weak" }),
      ui.text(
        "{1}{2} ({3})",
        s.subsCount ? fmtPct(s.subsHit) : "--",
        s.trend.subs,
        s.subsCount,
        { size: 11, color: "text-base" },
      ),
    ]),
    ui.divider(),
    ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Total", { size: 11, color: "text-weak" }),
      ui.text("{1}{2} · {3} tok", fmtPct(s.totalHit), s.trend.total, fmtTokens(s.totalTokens), {
        size: 11,
        color: "text-base",
      }),
    ]),
    ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Cache read", { size: 11, color: "text-weak" }),
      ui.text("{1} tok", fmtTokens(s.cacheReadTotal), { size: 11, color: "text-base" }),
    ]),
  ]
  if (s.cacheWriteTotal > 0) {
    rows.push(
      ui.row({ justify: "between", px: 6, py: 3 }, [
        ui.text("Cache write", { size: 11, color: "text-weak" }),
        ui.text("{1} tok", fmtTokens(s.cacheWriteTotal), { size: 11, color: "text-base" }),
      ]),
    )
  }
  if (s.savedCost != null) {
    rows.push(ui.divider(), ui.row({ justify: "between", px: 6, py: 3 }, [
      ui.text("Saved", { size: 11, color: "text-weak" }),
      ui.text("${1}", s.savedCost.toFixed(2), { size: 11, color: "status-success" }),
    ]))
  }
  return ui.box({ w: "full", h: "full", fill: "bg-base", opacity: 0.6, onPress: close }, [
    ui.frame(
      {
        pin: { right: 16, bottom: 80 },
        w: 300,
        fill: "surface-1",
        border: "border-strong",
        radius: 8,
        px: 12,
        py: 10,
        gap: 2,
      },
      rows,
    ),
  ])
}

export function installCacheStatus(ctx: any) {
  signal = ctx.CreateSignal()
  const server = ctx.GetService("Server")
  sessionId = ""
  generation = 0
  disposed = false
  cancelTimer = null
  state.summary = null
  state.error = ""
  state.popup = false
  ctx.Disposing?.Connect?.(() => {
    disposed = true
    cancelTimer?.cancel?.()
    cancelTimer = null
  })

  async function refresh() {
    const gen = generation
    const id = sessionId
    if (!id) return
    try {
      const summary = await fetchSummary(server, id)
      if (disposed || gen !== generation || id !== sessionId) return
      set({ summary, error: summary ? "" : "cache status: unavailable" })
    } catch (e: any) {
      if (!disposed && gen === generation && id === sessionId) set({ error: String(e?.message ?? e) })
    }
  }

  function tick(gen: number) {
    if (disposed || gen !== generation) return
    cancelTimer = null
    void refresh().finally(() => {
      if (disposed || gen !== generation || cancelTimer) return
      cancelTimer = task.delay(POLL_SECONDS, () => tick(gen))
    })
  }

  function syncSession(id: string) {
    if (disposed || !id || id === sessionId) return
    sessionId = id
    generation++
    const gen = generation
    cancelTimer?.cancel?.()
    cancelTimer = null
    set({ summary: null, error: "", popup: false })
    cancelTimer = task.delay(POLL_SECONDS, () => tick(gen))
    void refresh()
  }

  ctx.AddSlot({
    id: "cache-status",
    at: "composer.toolbar",
    order: 100,
    render(view: any, props: any) {
      syncSession(String(props?.sessionId ?? ""))
      return view.Memo("cache-status", signal.Version(), () => {
        const s = state.summary
        return ui.row({ px: 10, py: 3, gap: 6, align: "center" }, [
          ui.button({
            text: label(s),
            variant: "ghost-muted",
            onPress: view.Handler(() => set({ popup: !state.popup })),
          }),
          state.error && state.error !== label(s) ? ui.text(state.error, { size: 10, color: "status-warning" }) : ui.spacer(),
        ])
      })
    },
  })

  ctx.AddSlot({
    id: "cache-status-popup",
    at: "window.overlay",
    order: 100,
    render(view: any) {
      return view.Memo("cache-status-popup", signal.Version(), () => popup(view))
    },
  })
}