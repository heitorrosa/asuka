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
          tasks: {
            type: "array",
            items: {
              type: "object",
              properties: { goal_stale: { type: "boolean" } },
            },
          },
          messages: { type: "array", items: { type: "object" } },
          goal: {
            type: "object",
            properties: {
              version: { type: "number" },
              headline: { type: "string" },
              constraints: { type: "array", items: { type: "string" } },
              updated_at: { type: ["number", "null"] },
              expanded: { type: "boolean" },
            },
            required: ["version", "headline", "constraints", "updated_at", "expanded"],
            additionalProperties: false,
          },
        },
        required: ["root", "tasks", "messages"],
      },
    },
  },
  events: {},
})
