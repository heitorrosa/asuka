"""Permanent, worktree-isolated RL-style execution harness (stdlib only).

Modules:
- sandbox: isolated config/DB/board/log sandbox + fixture workdir + cleanup
- memo_stub: localhost MCP stub for opencode-memo
- runner: headless OpenCode runner, process-group tracking, port teardown
- capture: read-only DB/log telemetry (exact tokens, tool calls, signatures)
- canary: end-to-end real canary proof
"""
