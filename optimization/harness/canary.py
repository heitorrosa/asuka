"""End-to-end harness canary.

Usage:
  python3 optimization/harness/canary.py \
      --repo /home/h/.config/opencode \
      --out /tmp/opencode/canary-report.json

Steps:
1. Provision an isolated sandbox + localhost memo stub; fail closed if port
   8080 is occupied.
2. Port teardown proof: spawn a local HTTP 200 server on 127.0.0.1:8080 in its
   own process group, GET it, teardown_run it, verify 8080 is free.
3. Real headless canary: prompt "Reply with exactly CANARY_OK and nothing
   else." through the isolated OpenCode config/model, capture authoritative DB
   token totals, verify exit 0, CANARY_OK output, DB tokens > 0, capture
   completeness, and teardown/port-free.
4. Write the JSON report (the only retained artifact by default) and print it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

try:
    from . import capture as capture_mod
    from . import runner as runner_mod
    from . import sandbox as sandbox_mod
except ImportError:  # running as a script: optimization/harness/canary.py
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import capture as capture_mod  # type: ignore
    import runner as runner_mod  # type: ignore
    import sandbox as sandbox_mod  # type: ignore

CANARY_PROMPT = "Reply with exactly CANARY_OK and nothing else."
CANARY_PORT = 8080


_ENV_SECRET_NAMES = ("MEMO_TOKEN", "OPENCODE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")


def _redact(text: str, sandbox: Any = None) -> str:
    out = str(text or "")
    secrets: list[str] = []
    env = getattr(sandbox, "env", {}) if sandbox is not None else {}
    for name in _ENV_SECRET_NAMES:
        val = env.get(name) if isinstance(env, dict) else None
        if isinstance(val, str) and len(val) >= 6:
            secrets.append(val)
    for secret in secrets:
        out = out.replace(secret, "<redacted>")
    out = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1<redacted>", out)
    out = re.sub(r"(?i)((?:token|access|refresh|secret|password)\s*[=:]\s*)[^\s,;]+", r"\1<redacted>", out)
    out = re.sub(r"\bsk-[A-Za-z0-9_\-]{8,}", "sk-<redacted>", out)
    return out


def _tail(path: Optional[str | os.PathLike[str]], limit: int = 1800) -> str:
    if not path:
        return ""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-limit:]


def _safe_credential_diag(sandbox: Any) -> dict[str, Any]:
    info = getattr(sandbox, "credential_info", {}) or {}
    safe_keys = (
        "mode",
        "credential_rows",
        "migration_rows",
        "tables",
        "size_bytes",
        "source",
        "fallback_from",
    )
    diag = {k: info.get(k) for k in safe_keys if k in info}
    diag["credential_mode"] = getattr(sandbox, "credential_mode", "none")
    return diag


def _spawn_port_server(sandbox: Any, port: int = CANARY_PORT) -> tuple[Any, int, str]:
    runner_mod.ensure_port_free(port)
    logs_dir = Path(sandbox.logs_dir)
    stdout_path = logs_dir / "port-proof-server.stdout.log"
    stderr_path = logs_dir / "port-proof-server.stderr.log"
    script = (
        "import http.server, socketserver\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        body=b'OK'\n"
        "        self.send_response(200)\n"
        "        self.send_header('Content-Length', str(len(body)))\n"
        "        self.end_headers()\n"
        "        self.wfile.write(body)\n"
        "    def log_message(self, *a):\n"
        "        pass\n"
        "class S(socketserver.TCPServer):\n"
        "    allow_reuse_address = True\n"
        f"S(('127.0.0.1', {int(port)}), H).serve_forever()\n"
    )
    cmd = [sys.executable, "-u", "-c", script]
    start_kwargs = {
        "cwd": str(sandbox.workdir),
        "env": dict(sandbox.env),
        "shell": False,
        "close_fds": True,
        **runner_mod._popen_start_kwargs(),
    }
    out_f = open(stdout_path, "wb")
    err_f = open(stderr_path, "wb")
    started_at = runner_mod._now_iso()
    start_mono = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, **start_kwargs)
    finally:
        out_f.close()
        err_f.close()
    sandbox.track_process(proc)
    status: Optional[int] = None
    body = ""
    err_text = ""
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err_text = _tail(stderr_path, 800)
            break
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1.0) as resp:
                status = int(resp.status)
                body = resp.read().decode("utf-8", errors="replace")
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            time.sleep(0.08)
    wall_ms = int((time.monotonic() - start_mono) * 1000)
    rr = runner_mod.RunResult(
        exit_code=proc.poll(),
        timed_out=False,
        wall_ms=wall_ms,
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        session_ids=[],
        cmd=cmd,
        started_at=started_at,
        ended_at=runner_mod._now_iso(),
        pgid=int(proc.pid),
    )
    runner_mod._write_run_meta(
        stdout_path,
        cmd=cmd,
        cwd=Path(sandbox.workdir),
        env=dict(sandbox.env),
        prompt_chars=0,
        timeout_s=8.0,
    )
    if status != 200 or body != "OK":
        raise RuntimeError(
            f"port proof server failed to answer HTTP 200 OK (status={status} body={body!r} {err_text[:300]})"
        )
    return rr, status, body


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def run_canary(
    *,
    repo_dir: str,
    out_path: str,
    timeout_s: float = 180.0,
    model: str = runner_mod.DEFAULT_MODEL,
    task_id: Optional[str] = None,
    trial_id: Optional[str] = None,
    keep_sandbox: bool = False,
) -> tuple[int, dict[str, Any]]:
    out = Path(out_path)
    trial = trial_id or ("canary-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    report: dict[str, Any] = {
        "ok": False,
        "canary_prompt": CANARY_PROMPT,
        "model": model,
        "repo_dir": str(repo_dir),
        "trial_id": sandbox_mod.safe_trial_id(trial),
        "task_id": task_id,
        "report_path": str(out),
        "checks": {},
    }
    sandbox: Any = None
    sandbox_cleaned = False
    root_removed = False
    port_teardown_ok = False
    port_teardown_http_status: Optional[int] = None
    run: Any = None
    trace: Optional[dict[str, Any]] = None
    error_safe: Optional[str] = None
    try:
        try:
            runner_mod.ensure_port_free(CANARY_PORT)
        except Exception as exc:
            report["error"] = _redact(f"pre-provision port check failed: {exc}")
            report["checks"]["port_free_before"] = False
            _write_report(out, report)
            return 1, report
        report["checks"]["port_free_before"] = True

        sandbox = sandbox_mod.provision_sandbox(repo_dir, trial, keep=keep_sandbox)
        report["sandbox_root"] = str(sandbox.root)
        report["db_path"] = str(sandbox.db_path)
        report["credential"] = _safe_credential_diag(sandbox)
        report["env_diff_names"] = sandbox.env_diff_names()
        report["board"] = {}
        report["memo"] = {}

        cli = runner_mod.validate_cli_support(env=sandbox.env)
        report["cli"] = {"version": cli.get("version"), "flags": cli.get("flags")}
        report["checks"]["cli_flags"] = all(bool(v) for v in (cli.get("flags") or {}).values())

        # 2. Port teardown proof on the real canary port.
        server_rr, http_status, http_body = _spawn_port_server(sandbox, CANARY_PORT)
        report["checks"]["port_proof_http_status"] = http_status
        port_teardown_http_status = http_status
        runner_mod.teardown_run(server_rr, port=CANARY_PORT, sandbox=sandbox)
        try:
            runner_mod.ensure_port_free(CANARY_PORT)
            port_teardown_ok = True
        except Exception as exc:
            port_teardown_ok = False
            report["error"] = _redact(f"port teardown proof failed: {exc}", sandbox)
        report["checks"]["port_teardown_ok"] = port_teardown_ok
        if not port_teardown_ok:
            raise RuntimeError(report.get("error") or "port teardown proof failed")

        # 3. Real headless canary.
        try:
            run = runner_mod.run_headless(
                CANARY_PROMPT,
                sandbox=sandbox,
                timeout_s=float(timeout_s),
                model=model,
            )
            report["exit_code"] = run.exit_code
            report["timed_out"] = run.timed_out
            report["wall_ms"] = run.wall_ms
            report["session_ids"] = list(run.session_ids)
            report["stdout_path"] = run.stdout_path
            report["stderr_path"] = run.stderr_path
            trace = capture_mod.capture_trial(sandbox, run, task_id=task_id)
            raw_stdout = Path(run.stdout_path).read_text(encoding="utf-8", errors="replace")
            output_text = capture_mod.extract_output_text(run.stdout_path)
            canary_text_ok = ("CANARY_OK" in raw_stdout) or ("CANARY_OK" in output_text)
            tokens = dict(trace.get("tokens") or {})
            db_tokens_ok = (
                int(tokens.get("input", 0)) > 0
                and int(tokens.get("output", 0)) > 0
                and int(tokens.get("total", 0)) > 0
            )
            capture_complete = bool(trace.get("capture_complete"))
            report.update({
                "session": (trace.get("session_ids") or [None])[0],
                "session_ids": trace.get("session_ids"),
                "tokens": tokens,
                "cache_hit_ratio": trace.get("cache_hit_ratio"),
                "turns": trace.get("turns"),
                "router_turns": trace.get("router_turns"),
                "subagent_turns": trace.get("subagent_turns"),
                "round_trips": trace.get("round_trips"),
                "capture_complete": capture_complete,
                "token_source": trace.get("token_source"),
                "token_mismatch": trace.get("token_mismatch"),
                "message_tokens": trace.get("message_tokens"),
                "token_mismatch_sessions": trace.get("token_mismatch_sessions", {}),
                "static_overhead_tokens_estimate": trace.get("static_overhead_tokens_estimate"),
                "tool_calls": trace.get("tool_calls"),
                "failure_signatures": trace.get("failure_signatures"),
                "board": trace.get("board"),
                "memo": trace.get("memo"),
                "artifacts_paths": trace.get("artifacts_paths"),
                "checks": {
                    **report.get("checks", {}),
                    "port_teardown_ok": port_teardown_ok,
                    "exit_zero": run.exit_code == 0 and not run.timed_out,
                    "canary_text_ok": canary_text_ok,
                    "db_tokens_ok": db_tokens_ok,
                    "capture_complete": capture_complete,
                },
            })
            if not canary_text_ok or not db_tokens_ok or not capture_complete or run.exit_code != 0:
                report["error"] = _redact(
                    "canary failed checks: "
                    + json.dumps(report["checks"], sort_keys=True)
                    + " stderr_tail="
                    + _tail(run.stderr_path, 800)
                    + " stdout_tail="
                    + _tail(run.stdout_path, 800),
                    sandbox,
                )
        except Exception as exc:
            error_safe = _redact(f"headless canary error: {type(exc).__name__}: {exc}", sandbox)
            report["error"] = error_safe
            # Include safe process/auth diagnostics without secrets.
            tail_err = _tail(getattr(run, "stderr_path", None), 1200) or _tail(Path(sandbox.logs_dir) / "run", 0)
            if tail_err:
                report["stderr_tail"] = _redact(tail_err, sandbox)
            report["checks"]["headless_error"] = True
    except Exception as exc:
        error_safe = _redact(f"{type(exc).__name__}: {exc}", sandbox)
        report["error"] = error_safe
    finally:
        if run is not None:
            try:
                runner_mod.teardown_run(run, port=CANARY_PORT, sandbox=sandbox)
            except Exception as exc:
                report.setdefault("warnings", []).append(_redact(f"teardown_run: {exc}", sandbox))
                report["checks"]["port_teardown_ok"] = False
                port_teardown_ok = False
        if sandbox is not None:
            try:
                root = Path(sandbox.root)
                sandbox_mod.cleanup_sandbox(sandbox, keep=keep_sandbox)
                sandbox_cleaned = True
                root_removed = not root.exists()
            except Exception as exc:
                report.setdefault("warnings", []).append(_redact(f"cleanup_sandbox: {exc}", sandbox))
        try:
            port_free_after = False
            runner_mod.ensure_port_free(CANARY_PORT)
            port_free_after = True
        except Exception as exc:
            port_free_after = False
            report.setdefault("warnings", []).append(_redact(f"port after cleanup: {exc}", sandbox))

    checks = report.get("checks", {})
    ok = bool(
        port_teardown_ok
        and port_free_after
        and checks.get("exit_zero")
        and checks.get("canary_text_ok")
        and checks.get("db_tokens_ok")
        and checks.get("capture_complete")
        and not report.get("error")
    )
    report["ok"] = ok
    report["port_teardown_ok"] = port_teardown_ok
    report["port_free_after"] = port_free_after
    report["sandbox_cleaned"] = sandbox_cleaned
    report["root_removed"] = root_removed
    if keep_sandbox and sandbox is not None:
        report["kept_sandbox_root"] = str(sandbox.root)
    if error_safe and not report.get("error"):
        report["error"] = error_safe
    _write_report(out, report)
    return (0 if ok else 1), report


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Harness RL end-to-end canary")
    parser.add_argument("--repo", default="/home/h/.config/opencode")
    parser.add_argument("--out", default="/tmp/opencode/canary-report.json")
    parser.add_argument("--timeout-s", type=float, default=180.0)
    parser.add_argument("--model", default=runner_mod.DEFAULT_MODEL)
    parser.add_argument("--task-id", default=os.environ.get("OPENCODE_TASK_ID"))
    parser.add_argument("--trial-id", default=None)
    parser.add_argument("--keep-sandbox", action="store_true")
    args = parser.parse_args(argv)
    code, report = run_canary(
        repo_dir=args.repo,
        out_path=args.out,
        timeout_s=args.timeout_s,
        model=args.model,
        task_id=args.task_id,
        trial_id=args.trial_id,
        keep_sandbox=args.keep_sandbox,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
