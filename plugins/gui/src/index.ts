import * as PluginSdk from "@opencode/plugin"
import * as fs from "node:fs/promises"
import * as os from "node:os"
import * as path from "node:path"
import { Board } from "./rpc.ts"

const ACTIVE_STATUSES = new Set(["queued", "ready", "dispatching", "running", "review"])

async function readJson(file: string): Promise<any> {
  try {
    return JSON.parse(await fs.readFile(file, "utf8"))
  } catch {
    return null
  }
}

function extractGoal(msgs: any) {
  const raw = !Array.isArray(msgs) && msgs && typeof msgs.goal === "object" && msgs.goal ? msgs.goal : null
  if (!raw) return null
  const version = Number(raw.version)
  return {
    version: Number.isFinite(version) && version >= 0 ? Math.floor(version) : 0,
    headline: typeof raw.headline === "string" ? raw.headline : "",
    constraints: Array.isArray(raw.constraints)
      ? raw.constraints.filter((c: any) => typeof c === "string")
      : [],
    updated_at: typeof raw.updated_at === "number" && Number.isFinite(raw.updated_at) ? raw.updated_at : null,
    expanded: raw.expanded === true,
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
    const out = { ...t }
    if (ACTIVE_STATUSES.has(out.status) && (Number(out.goal_version) || 0) < goalVersion) out.goal_stale = true
    else delete out.goal_stale
    return out
  })
  return goal ? { root, tasks: stamped, messages, goal } : { root, tasks: stamped, messages }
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
