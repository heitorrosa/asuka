import * as PluginSdk from "@opencode/plugin"
import * as fs from "node:fs/promises"
import * as os from "node:os"
import * as path from "node:path"
import { Board } from "./rpc.ts"

const ACTIVE_STATUSES = new Set(["queued", "ready", "dispatching", "running", "review"])
const DONE_STATUSES = new Set(["done", "failed", "cancelled", "stalled"])
const MAX_TASKS = 200
const MAX_MESSAGES = 100
const MAX_LIST = 12
const MAX_TEXT = 500
const MAX_GOAL_ITEM = 200
const MAX_GOAL_PROMPT = 4000
const TASK_KEYS = [
  "id", "status", "title", "agent", "attempts", "session_id", "session_ids",
  "worktree", "deps", "files_touched", "evidence", "last_verdict",
  "ended_at", "updated_at", "created_at",
]
const MESSAGE_KEYS = ["id", "seq", "type", "from", "to", "body", "text", "ts", "time"]

async function readJson(file: string): Promise<any> {
  try {
    return JSON.parse(await fs.readFile(file, "utf8"))
  } catch {
    return null
  }
}

function clip(v: any, depth = 0): any {
  if (typeof v === "string") return v.length > MAX_TEXT ? v.slice(0, MAX_TEXT) : v
  if (Array.isArray(v)) return v.slice(0, MAX_LIST).map((x) => clip(x, depth + 1))
  if (v && typeof v === "object" && depth < 2) {
    const out: any = {}
    for (const [k, val] of Object.entries(v).slice(0, MAX_LIST)) out[k] = clip(val, depth + 1)
    return out
  }
  return v && typeof v === "object" ? null : v
}

function project(src: any, keys: string[]): any {
  const out: any = {}
  for (const k of keys) {
    if (src?.[k] != null) out[k] = clip(src[k])
  }
  return out
}

function goalList(v: any): string[] {
  if (!Array.isArray(v)) return []
  return v
    .filter((c: any) => typeof c === "string")
    .slice(0, MAX_LIST)
    .map((c: string) => c.slice(0, MAX_GOAL_ITEM))
}

function extractGoal(msgs: any) {
  const raw = !Array.isArray(msgs) && msgs && typeof msgs.goal === "object" && msgs.goal ? msgs.goal : null
  if (!raw) return null
  const version = Number(raw.version)
  const expansion = raw.expansion && typeof raw.expansion === "object" ? raw.expansion : {}
  return {
    version: Number.isFinite(version) && version >= 0 ? Math.floor(version) : 0,
    headline: typeof raw.headline === "string" ? raw.headline : "",
    constraints: goalList(raw.constraints),
    updated_at: typeof raw.updated_at === "number" && Number.isFinite(raw.updated_at) ? raw.updated_at : null,
    expanded: raw.expanded === true,
    source_prompt: typeof raw.source_prompt === "string" ? raw.source_prompt.slice(0, MAX_GOAL_PROMPT) : "",
    expansion: {
      architecture: goalList(expansion.architecture),
      non_goals: goalList(expansion.non_goals),
      open_gaps: goalList(expansion.open_gaps),
    },
  }
}

export async function readBoardSnapshot(sessionID: string) {
  const dir = path.join(os.homedir(), ".local", "share", "opencode", "board")
  const key = /^[A-Za-z0-9_-]{0,128}$/.test(sessionID ?? "") ? sessionID : "default"
  const bind = await readJson(path.join(dir, "bind.json"))
  const entry = bind?.[key]
  const aliases = bind && typeof bind.aliases === "object" && bind.aliases ? bind.aliases : undefined
  const root = entry?.root || entry || aliases?.[key] || sessionID
  const tasksData = await readJson(path.join(dir, `${root}.tasks.json`))
  const msgs = await readJson(path.join(dir, `${root}.json`))
  const tasks = Object.values(tasksData?.tasks ?? tasksData ?? {})
  const messages = Array.isArray(msgs) ? msgs : (msgs?.messages ?? [])
  const goal = extractGoal(msgs)
  const goalVersion = goal ? Number(goal.version) || 0 : 0
  const stamped = tasks.map((t: any) => {
    const out = project(t, TASK_KEYS)
    if (ACTIVE_STATUSES.has(out.status) && (Number(t?.goal_version) || 0) < goalVersion) out.goal_stale = true
    return out
  })
  const active = stamped.filter((t) => !DONE_STATUSES.has(t.status))
  const done = stamped.filter((t) => DONE_STATUSES.has(t.status)).slice(-Math.max(0, MAX_TASKS - active.length))
  const capped = [...active, ...done].slice(0, MAX_TASKS)
  const cappedMessages = messages.slice(-MAX_MESSAGES).map((m: any) => project(m, MESSAGE_KEYS))
  return goal ? { root, tasks: capped, messages: cappedMessages, goal } : { root, tasks: capped, messages: cappedMessages }
}

export default PluginSdk.Plugin.define({
  id: "gui",
  async setup(ctx) {
    const registration = await ctx.rpc.register(Board, {
      snapshot: async ({ sessionID }) => readBoardSnapshot(sessionID),
    })
    return () => registration.dispose()
  },
})
