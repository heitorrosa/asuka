// Generative-ui plugin entry: registers the ui_preview tools at setup.
import { Plugin } from "@opencode/plugin";
import { registerTools } from "./src/fence.js";
import { registerHtmlTools } from "./src/html.js";

export default Plugin.define({
  id: "generative-ui",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      registerTools(editor);
      registerHtmlTools(editor);
    });
  },
});
