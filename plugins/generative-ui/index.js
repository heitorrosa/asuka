// Generative-ui plugin entry: registers the ui_preview tool at setup.
import { Plugin } from "@opencode/plugin";
import { registerTools } from "./src/fence.js";

export default Plugin.define({
  id: "generative-ui",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      registerTools(editor);
    });
  },
});
