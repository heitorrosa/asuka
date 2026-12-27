import * as PluginSdk from "@opencode/plugin"
import * as fs from "node:fs/promises"
import * as os from "node:os"
import * as path from "node:path"
import { Board } from "./rpc.ts"

async function readJson(file: string): Promise<any> {
  try {
    return JSON.parse(await fs.readFile(file, "utf8"))
  } catch {
    return null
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
  return { root, tasks, messages }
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
