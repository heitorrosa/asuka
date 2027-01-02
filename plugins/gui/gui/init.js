import * as plugin from "@opencode/plugin"
import * as ui from "@opencode/ui"

export default plugin.defineWindow((ctx) => {
  // shortcut: local host contract may not expose AddCodeBlock/ui.genUi, upgrade when v2.7.0 GUI contract confirms
  if (typeof ctx?.AddCodeBlock !== "function" || typeof ui.genUi !== "function") return
  ctx.AddCodeBlock({
    id: "outline",
    languages: ["ui"],
    render(_view, props) {
      return ui.genUi({ source: props.code, streaming: props.streaming })
    },
  })
})
