import { Rpc } from "@opencode/plugin/rpc"

const STR = { type: "string" }
const NUM_OR_STR = { type: ["number", "string"] }
const NUM_OR_STR_OR_NULL = { type: ["number", "string", "null"] }
const STR_LIST = { type: "array", items: { type: "string" }, maxItems: 12 }
const GOAL_LIST = { type: "array", items: { type: "string", maxLength: 200 }, maxItems: 12 }
const EVIDENCE = { type: ["string", "array"], items: { type: "string" }, maxItems: 12 }

export const Board = Rpc.define({
  id: "gui",
  methods: {
    snapshot: {
      input: {
        type: "object",
        properties: { sessionID: STR },
        required: ["sessionID"],
        additionalProperties: false,
      },
      output: {
        type: "object",
        properties: {
          root: STR,
          tasks: {
            type: "array",
            maxItems: 200,
            items: {
              type: "object",
              additionalProperties: false,
              properties: {
                id: STR,
                status: STR,
                title: STR,
                agent: STR,
                attempts: { type: "number" },
                session_id: STR,
                session_ids: STR_LIST,
                worktree: { type: ["object", "string", "null"] },
                deps: STR_LIST,
                files_touched: STR_LIST,
                evidence: EVIDENCE,
                last_verdict: STR,
                ended_at: NUM_OR_STR_OR_NULL,
                updated_at: NUM_OR_STR_OR_NULL,
                created_at: NUM_OR_STR_OR_NULL,
                goal_stale: { type: "boolean" },
              },
            },
          },
          messages: {
            type: "array",
            maxItems: 100,
            items: {
              type: "object",
              additionalProperties: false,
              properties: {
                id: { type: ["string", "number"] },
                seq: { type: "number" },
                type: STR,
                from: STR,
                to: STR,
                body: STR,
                text: STR,
                ts: NUM_OR_STR,
                time: {
                  type: "object",
                  properties: { created: NUM_OR_STR },
                  additionalProperties: false,
                },
              },
            },
          },
          goal: {
            type: "object",
            properties: {
              version: { type: "number" },
              headline: STR,
              constraints: GOAL_LIST,
              updated_at: { type: ["number", "null"] },
              expanded: { type: "boolean" },
              source_prompt: { type: "string", maxLength: 4000 },
              expansion: {
                type: "object",
                properties: {
                  architecture: GOAL_LIST,
                  non_goals: GOAL_LIST,
                  open_gaps: GOAL_LIST,
                },
                required: ["architecture", "non_goals", "open_gaps"],
                additionalProperties: false,
              },
            },
            required: [
              "version", "headline", "constraints", "updated_at", "expanded",
              "source_prompt", "expansion",
            ],
            additionalProperties: false,
          },
        },
        required: ["root", "tasks", "messages"],
      },
    },
  },
  events: {},
})
