"""Minimal isolated opencode-memo MCP stub for the harness.

Stdlib only. Speaks enough MCP Streamable HTTP / JSON-RPC for the
opencode-memo plugin: initialize, tools/list, tools/call (memory_save,
memory_search, memory_delete, skill_sync, skill_get, skill_put,
skill_update, skill_install), resources/list and resources/read.

Every request is recorded as one JSON line. Credentials/tokens are never
written to the log. State and logs live under the sandbox root when used
from sandbox.py; no live memo endpoint is ever contacted.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

TOOL_NAMES = [
    "memory_save",
    "memory_search",
    "memory_delete",
    "skill_sync",
    "skill_get",
    "skill_put",
    "skill_update",
    "skill_install",
]


def _tool_list() -> list[dict[str, Any]]:
    descriptions = {
        "memory_save": "Save a durable memory entry.",
        "memory_search": "Search durable memories.",
        "memory_delete": "Delete a durable memory entry.",
        "skill_sync": "Sync local skills with the stub index.",
        "skill_get": "Fetch a skill by name.",
        "skill_put": "Create or replace a skill.",
        "skill_update": "Update a skill.",
        "skill_install": "Install a skill by name.",
    }
    return [
        {
            "name": name,
            "description": descriptions.get(name, name),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": True,
            },
        }
        for name in TOOL_NAMES
    ]


class _Handler(BaseHTTPRequestHandler):
    server_version = "MemoStub/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib hook
        # Keep test output quiet; requests are recorded in JSONL instead.
        return

    @property
    def stub(self) -> "MemoStub":
        return self.server.stub  # type: ignore[attr-defined]

    def _send(self, status: int, body: bytes, content_type: str, extra: Optional[dict[str, str]] = None) -> None:
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _record(self, entry: dict[str, Any]) -> None:
        self.stub._record(entry)

    def do_GET(self) -> None:  # noqa: N802 - stdlib hook
        self._record({
            "method": "GET",
            "path": self.path,
            "status": 405,
            "auth_ok": self._auth_ok(),
        })
        self._send(405, b"method not allowed", "text/plain; charset=utf-8")

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib hook
        self._record({
            "method": "DELETE",
            "path": self.path,
            "status": 204,
            "auth_ok": self._auth_ok(),
        })
        self._send(204, b"", "")

    def _auth_ok(self) -> bool:
        expected = self.stub.token
        if not expected:
            return True
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {expected}"

    def do_POST(self) -> None:  # noqa: N802 - stdlib hook
        seq = self.stub._next_seq()
        started = time.monotonic()
        accept = self.headers.get("Accept", "")
        extra: dict[str, str] = {}
        entry: dict[str, Any] = {
            "seq": seq,
            "ts": _now_iso(),
            "http_method": "POST",
            "path": self.path,
            "accept": accept,
            "auth_ok": self._auth_ok(),
        }
        if not entry["auth_ok"]:
            payload = {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "unauthorized"}}
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            entry.update({"status": 401, "method": "unauthorized", "duration_ms": _elapsed_ms(started)})
            self._record(entry)
            self._send(401, body, "application/json")
            return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            message = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            payload = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            entry.update({"status": 400, "method": "parse_error", "duration_ms": _elapsed_ms(started)})
            self._record(entry)
            self._send(400, body, "application/json")
            return

        method = str(message.get("method") or "")
        msg_id = message.get("id")
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        entry["method"] = method or "(none)"
        if msg_id is not None:
            entry["id"] = msg_id
        if method == "tools/call":
            entry["tool"] = str(params.get("name") or "")
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            entry["argument_keys"] = sorted(str(k) for k in args.keys())
        if method == "initialize":
            session_id = f"memo-stub-{self.stub._next_session()}"
            self.stub._last_session_id = session_id
            extra["mcp-session-id"] = session_id
            entry["session_id"] = session_id
        elif self.headers.get("mcp-session-id"):
            entry["session_id"] = self.headers.get("mcp-session-id")

        # JSON-RPC notifications (no id) get an empty 202. The plugin and MCP
        # clients send notifications/initialized this way.
        if not method or method.startswith("notifications/") or msg_id is None:
            entry.update({"status": 202, "notification": True, "duration_ms": _elapsed_ms(started)})
            self._record(entry)
            self._send(202, b"", "", extra)
            return

        payload = self.stub._dispatch(method, msg_id, params)
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sse = _wants_sse(accept)
        entry.update({
            "status": 200,
            "sse": sse,
            "response_bytes": len(body),
            "duration_ms": _elapsed_ms(started),
        })
        self._record(entry)
        if sse:
            frame = b"event: message\ndata: " + body + b"\n\n"
            self._send(200, frame, "text/event-stream", {"Mcp-Session-Id": self.stub._last_session_id or "memo-stub"})
        else:
            self._send(200, body, "application/json", extra)


def _wants_sse(accept: str) -> bool:
    a = (accept or "").lower()
    if "text/event-stream" not in a:
        return False
    # The opencode-memo plugin sends "application/json, text/event-stream".
    # Prefer JSON unless the client explicitly asks for only SSE.
    return "application/json" not in a


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


class MemoStub:
    """In-process MCP stub server bound to 127.0.0.1 on an ephemeral port."""

    def __init__(
        self,
        *,
        log_path: Optional[str | os.PathLike[str]] = None,
        state_path: Optional[str | os.PathLike[str]] = None,
        token: str = "",
        host: str = "127.0.0.1",
        port: int = 0,
        summary_text: str = "# memo (stub) — summary\nmemo-stub deterministic summary",
    ) -> None:
        self.host = host
        self.port = int(port)
        self.token = token
        self.summary_text = summary_text
        self.log_path = Path(log_path) if log_path else None
        self.state_path = Path(state_path) if state_path else None
        self.requests = 0
        self.state: dict[str, Any] = {"memories": 0, "skills": {}, "syncs": 0, "tools": {}}
        self._lock = threading.Lock()
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._seq = 0
        self._session_seq = 0
        self._last_session_id: Optional[str] = None
        self.started = False

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> "MemoStub":
        if self.started:
            return self
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        if self.state_path is not None:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
        server = ThreadingHTTPServer((self.host, self.port), _Handler)
        server.daemon_threads = True
        server.allow_reuse_address = True
        server.stub = self  # type: ignore[attr-defined]
        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        self.started = True
        return self

    def stop(self) -> None:
        server = self._server
        thread = self._thread
        self._server = None
        self._thread = None
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)
        self.started = False
        self._write_state()

    def __enter__(self) -> "MemoStub":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    # -- accessors ---------------------------------------------------------
    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    @property
    def address(self) -> tuple[str, int]:
        return (self.host, self.port)

    def read_requests(self) -> list[dict[str, Any]]:
        if self.log_path is None or not self.log_path.exists():
            return []
        out: list[dict[str, Any]] = []
        with self.log_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    # -- internals ---------------------------------------------------------
    def _next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def _next_session(self) -> int:
        with self._lock:
            self._session_seq += 1
            return self._session_seq

    def _record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self.requests += 1
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, sort_keys=True, separators=(",", ":")) + "\n")
                    fh.flush()

    def _write_state(self) -> None:
        if self.state_path is None:
            return
        snapshot = {
            "requests": self.requests,
            "memories": self.state.get("memories", 0),
            "skills": sorted(self.state.get("skills", {}).keys()),
            "syncs": self.state.get("syncs", 0),
            "tools": dict(sorted(self.state.get("tools", {}).items())),
        }
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
            tmp.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            pass

    def _tool_result(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tools = self.state.setdefault("tools", {})
        tools[name] = int(tools.get(name, 0)) + 1
        if name == "memory_save":
            self.state["memories"] = int(self.state.get("memories", 0)) + 1
            return {"ok": True, "id": f"mem-{self.state['memories']}", "saved": True}
        if name == "memory_search":
            return {"ok": True, "count": 0, "results": []}
        if name == "memory_delete":
            return {"ok": True, "deleted": True, "id": args.get("id")}
        if name == "skill_sync":
            self.state["syncs"] = int(self.state.get("syncs", 0)) + 1
            known = args.get("known") if isinstance(args.get("known"), list) else []
            return {
                "agent_id": args.get("agent_id") or f"memo-stub-agent-{self.state['syncs']}",
                "files_to_delete": [],
                "files_to_write": [],
                "known_count": len(known),
            }
        if name == "skill_get":
            return {"ok": True, "name": args.get("name"), "found": False}
        if name in ("skill_put", "skill_update", "skill_install", "skill_create"):
            skill_name = str(args.get("name") or "")
            if skill_name:
                self.state.setdefault("skills", {})[skill_name] = {"description": args.get("description", "")}
            return {"ok": True, "name": skill_name, "stored": bool(skill_name)}
        return {"ok": False, "error": f"unknown tool: {name}"}

    def _dispatch(self, method: str, msg_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            protocol = params.get("protocolVersion") or "2024-11-05"
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {"listChanged": False}, "resources": {}},
                    "serverInfo": {"name": "memo-stub", "version": "1.0.0"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": _tool_list()}}
        if method == "tools/call":
            name = str(params.get("name") or "")
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            if name not in TOOL_NAMES:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({"ok": False, "error": f"unknown tool: {name}"}, sort_keys=True)}],
                    },
                }
            result = self._tool_result(name, args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "isError": False,
                    "content": [{"type": "text", "text": json.dumps(result, sort_keys=True, separators=(",", ":"))}],
                },
            }
        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "resources": [{"uri": "memo://summary", "name": "summary", "mimeType": "text/plain"}]
                },
            }
        if method == "resources/read":
            uri = str(params.get("uri") or "memo://summary")
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"contents": [{"uri": uri, "mimeType": "text/plain", "text": self.summary_text}]},
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def _demo_token() -> str:
    # Deterministic non-secret test token; never a live credential.
    return "harness-memo-test-token-" + hashlib.sha256(b"harness-rl-memo-stub").hexdigest()[:12]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the isolated memo stub (foreground)")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--log", default=None)
    parser.add_argument("--token", default=_demo_token())
    args = parser.parse_args()
    stub = MemoStub(port=args.port, log_path=args.log, token=args.token).start()
    print(json.dumps({"url": stub.url, "host": stub.host, "port": stub.port}), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stub.stop()
