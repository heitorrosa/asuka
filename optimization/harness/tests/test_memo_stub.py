"""Offline unit tests for the localhost memo MCP stub."""
from __future__ import annotations

import http.client
import json
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

import memo_stub as memo_mod  # noqa: E402


def _post(port: int, payload: dict, *, token: str | None = None, accept: str = "application/json", path: str = "/mcp") -> tuple[int, dict[str, str], str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json", "Accept": accept}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload)
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, text
    finally:
        conn.close()


def _rpc(method: str, params: dict | None = None, *, msg_id: int | None = 1) -> dict:
    out: dict = {"jsonrpc": "2.0", "method": method}
    if msg_id is not None:
        out["id"] = msg_id
    if params is not None:
        out["params"] = params
    return out


def _tool_call(stub: memo_mod.MemoStub, name: str, args: dict | None = None) -> tuple[int, dict, str]:
    status, hdrs, text = _post(
        stub.port,
        _rpc("tools/call", {"name": name, "arguments": args or {}}),
        token=stub.token,
    )
    return status, hdrs, text


class MemoStubTests(unittest.TestCase):
    def test_initialize_returns_session_id_and_logs_without_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "memo.jsonl"
            token = "super-secret-token-value"
            with memo_mod.MemoStub(log_path=log_path, token=token) as stub:
                self.assertTrue(stub.url.startswith("http://127.0.0.1:"))
                status, headers, text = _post(
                    stub.port,
                    _rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t"}}),
                    token=token,
                    accept="application/json, text/event-stream",
                )
                self.assertEqual(status, 200)
                self.assertIn("mcp-session-id", headers)
                self.assertTrue(headers["mcp-session-id"].startswith("memo-stub-"))
                self.assertIn("application/json", headers["content-type"])
                payload = json.loads(text)
                self.assertEqual(payload["id"], 1)
                self.assertEqual(payload["result"]["protocolVersion"], "2024-11-05")
                self.assertIn("tools", payload["result"]["capabilities"])
                self.assertEqual(payload["result"]["serverInfo"]["name"], "memo-stub")
                raw_log = log_path.read_text(encoding="utf-8")
                self.assertNotIn(token, raw_log)
                lines = [json.loads(l) for l in raw_log.splitlines() if l.strip()]
                self.assertEqual(len(lines), 1)
                self.assertEqual(lines[0]["method"], "initialize")
                self.assertEqual(lines[0]["session_id"], headers["mcp-session-id"])
                self.assertTrue(lines[0]["auth_ok"])

    def test_unauthorized_401_and_token_not_logged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "memo.jsonl"
            token = "correct-horse-battery-staple"
            wrong = "wrong-secret-xyz"
            with memo_mod.MemoStub(log_path=log_path, token=token) as stub:
                status, _, body = _post(stub.port, _rpc("tools/list"), token=wrong)
                self.assertEqual(status, 401)
                self.assertEqual(json.loads(body)["error"]["code"], -32001)
                status2, _, _ = _post(stub.port, _rpc("tools/list"), token=token)
                self.assertEqual(status2, 200)
            raw_log = log_path.read_text(encoding="utf-8")
            self.assertNotIn(token, raw_log)
            self.assertNotIn(wrong, raw_log)
            records = [json.loads(l) for l in raw_log.splitlines() if l.strip()]
            self.assertEqual([r["status"] for r in records], [401, 200])
            self.assertEqual([r["auth_ok"] for r in records], [False, True])

    def test_notification_gets_202(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="t0ken").start()
            try:
                status, _, body = _post(stub.port, _rpc("notifications/initialized", msg_id=None), token="t0ken")
                self.assertEqual(status, 202)
                self.assertEqual(body, "")
            finally:
                stub.stop()
            records = stub.read_requests()
            self.assertEqual(records[0]["method"], "notifications/initialized")
            self.assertTrue(records[0]["notification"])

    def test_tools_list_contains_required_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="tok").start()
            try:
                status, _, text = _post(stub.port, _rpc("tools/list"), token="tok")
                self.assertEqual(status, 200)
                names = [t["name"] for t in json.loads(text)["result"]["tools"]]
                for expected in (
                    "memory_save",
                    "memory_search",
                    "memory_delete",
                    "skill_sync",
                    "skill_get",
                    "skill_put",
                    "skill_update",
                    "skill_install",
                ):
                    self.assertIn(expected, names)
                for tool in json.loads(text)["result"]["tools"]:
                    self.assertEqual(tool["inputSchema"]["type"], "object")
            finally:
                stub.stop()

    def test_tools_calls_deterministic_results(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="tok").start()
            try:
                def result_payload(name: str, args: dict | None = None) -> dict:
                    status, _, text = _tool_call(stub, name, args)
                    self.assertEqual(status, 200)
                    body = json.loads(text)
                    self.assertFalse(body["result"]["isError"])
                    return json.loads(body["result"]["content"][0]["text"])

                self.assertEqual(result_payload("memory_save", {"content": "x"}), {"ok": True, "id": "mem-1", "saved": True})
                self.assertEqual(result_payload("memory_save", {"content": "y"})["id"], "mem-2")
                self.assertEqual(result_payload("memory_search")["results"], [])
                self.assertTrue(result_payload("memory_delete", {"id": "mem-1"})["ok"])
                sync1 = result_payload("skill_sync", {"known": [{"name": "s", "hash": "h", "version": 1}], "harness": "opencode"})
                self.assertEqual(sync1["files_to_delete"], [])
                self.assertEqual(sync1["files_to_write"], [])
                self.assertEqual(sync1["agent_id"], "memo-stub-agent-1")
                self.assertEqual(sync1["known_count"], 1)
                sync2 = result_payload("skill_sync", {"known": [], "agent_id": "agent-keep"})
                self.assertEqual(sync2["agent_id"], "agent-keep")
                get = result_payload("skill_get", {"name": "missing"})
                self.assertEqual(get["found"], False)
                put = result_payload("skill_put", {"name": "demo", "description": "d", "body": "b"})
                self.assertEqual(put, {"ok": True, "name": "demo", "stored": True})
                self.assertTrue(result_payload("skill_update", {"name": "demo"})["stored"])
                self.assertTrue(result_payload("skill_install", {"name": "other"})["stored"])
            finally:
                stub.stop()

    def test_unknown_tool_and_method_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="tok").start()
            try:
                status, _, text = _tool_call(stub, "not_a_tool")
                self.assertEqual(status, 200)
                body = json.loads(text)
                self.assertTrue(body["result"]["isError"])
                payload = json.loads(body["result"]["content"][0]["text"])
                self.assertFalse(payload["ok"])
                status2, _, text2 = _post(stub.port, _rpc("does/not/exist"), token="tok")
                self.assertEqual(status2, 200)
                self.assertEqual(json.loads(text2)["error"]["code"], -32601)
            finally:
                stub.stop()

    def test_resources_read_and_sse_negotiation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="tok").start()
            try:
                status, headers, text = _post(
                    stub.port,
                    _rpc("resources/read", {"uri": "memo://summary"}),
                    token="tok",
                    accept="application/json, text/event-stream",
                )
                self.assertEqual(status, 200)
                self.assertIn("application/json", headers["content-type"])
                summary = json.loads(text)["result"]["contents"][0]["text"]
                self.assertIn("memo-stub", summary)

                status2, headers2, text2 = _post(
                    stub.port,
                    _rpc("resources/read", {"uri": "memo://summary"}),
                    token="tok",
                    accept="text/event-stream",
                )
                self.assertEqual(status2, 200)
                self.assertIn("text/event-stream", headers2["content-type"])
                self.assertTrue(text2.startswith("event: message\ndata: "))
                data_line = [l for l in text2.splitlines() if l.startswith("data: ")][0]
                payload = json.loads(data_line[len("data: "):])
                self.assertIn("memo-stub", payload["result"]["contents"][0]["text"])

                status3, _, _ = _post(stub.port, _rpc("resources/list"), token="tok")
                self.assertEqual(status3, 200)
            finally:
                stub.stop()

    def test_context_manager_stop_closes_port_and_writes_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "state"
            log_path.mkdir()
            req_log = log_path / "requests.jsonl"
            state_path = log_path / "state.json"
            stub = memo_mod.MemoStub(log_path=req_log, state_path=state_path, token="tok")
            with stub:
                port = stub.port
                status, _, _ = _post(port, _rpc("ping"), token="tok")
                self.assertEqual(status, 200)
                status, _, _ = _post(port, _rpc("tools/call", {"name": "memory_save", "arguments": {}}), token="tok")
                self.assertEqual(status, 200)
            self.assertGreater(stub.requests, 0)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["requests"], stub.requests)
            self.assertEqual(state["memories"], 1)
            self.assertEqual(state["tools"]["memory_save"], 1)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            with self.assertRaises(OSError):
                conn.request("GET", "/mcp")
                conn.getresponse()
            conn.close()

    def test_get_returns_405_and_is_logged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = memo_mod.MemoStub(log_path=Path(tmp) / "memo.jsonl", token="tok").start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", stub.port, timeout=5)
                conn.request("GET", "/mcp", headers={"Authorization": "Bearer tok"})
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 405)
            finally:
                stub.stop()
            self.assertEqual(stub.read_requests()[-1]["method"], "GET")
            self.assertEqual(stub.read_requests()[-1]["status"], 405)


if __name__ == "__main__":
    unittest.main()
