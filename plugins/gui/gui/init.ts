import * as plugin from "@opencode/plugin"
import { installBoardPanel } from "./board-panel.ts"
import { installCacheStatus } from "./cache-status.ts"

export default plugin.defineWindow((ctx) => {
  installBoardPanel(ctx)
  installCacheStatus(ctx)
})
