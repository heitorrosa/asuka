import { Rpc } from "@opencode/plugin/rpc"

export const Board = Rpc.define({
  id: "gui",
  methods: {
    snapshot: {
      input: {
        type: "object",
        properties: { sessionID: { type: "string" } },
        required: ["sessionID"],
        additionalProperties: false,
      },
      output: {
        type: "object",
        properties: {
          root: { type: "string" },
          tasks: { type: "array", items: { type: "object" } },
          messages: { type: "array", items: { type: "object" } },
        },
        required: ["root", "tasks", "messages"],
      },
    },
  },
  events: {},
})
