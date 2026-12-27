import * as plugin from "@opencode/plugin"
import { installBoardPanel } from "../src/board-panel.ts"
import { installCacheStatus } from "../src/cache-status.ts"

export default plugin.defineWindow((ctx) => {
  installBoardPanel(ctx)
  installCacheStatus(ctx)
})
