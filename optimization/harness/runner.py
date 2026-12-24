"""Headless OpenCode runner with process-group tracking and port teardown.

Standard library only, shell=False always. After a normal main-process exit we
intentionally DO NOT reap descendants yet (a verifier may need to inspect a
live background server); teardown_run reaps the tracked process group and
verifies the port is free.

Process-escape limits (documented per brief): only processes that remain in
the spawned process group/session can be killed by pgid. A descendant that
calls setsid()/setpgid() to escape the group, double-forks into a new group,
or is started outside the sandbox is not tracked. On Windows, taskkill /T
covers the descendant tree alive at kill time, but not detached processes.
ensure_port_free only checks bindability; it never kills an unrelated owner.
"""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_OPENCODE_BIN = "/home/h/.opencode/bin/opencode"
_REQUIRED_HELP_FLAGS = ("--standalone", "--format", "--model", "--session")
_SESSION_ID_RE = re.compile(r"\bses_[A-Za-z0-9_-]+")


class PortBusyError(RuntimeError):
    """Port is occupied; owner info is included when discoverable."""

    def __init__(self, port: int, owner: str = "") -> None:
        self.port = int(port)
        self.owner = owner or "unknown owner"
        super().__init__(f"port {self.port} is already in use ({self.owner})")


@dataclass
class RunResult:
    exit_code: Optional[int]
    timed_out: bool
    wall_ms: int
    stdout_path: str
    stderr_path: str
    session_ids: list[str]
    cmd: list[str]
    started_at: str
    ended_at: str
    pgid: Optional[int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _platform_name(platform_name: Optional[str] = None) -> str:
    if platform_name is not None:
        return platform_name
    return "nt" if os.name == "nt" else "posix"


def resolve_opencode_bin(env: Optional[dict[str, str]] = None) -> str:
    source = env if env is not None else os.environ
    override = str(source.get("OPENCODE_BIN") or "").strip()
    if override:
        return override
    default = Path(DEFAULT_OPENCODE_BIN)
    if default.is_file():
        return str(default)
    found = shutil.which("opencode", path=source.get("PATH"))
    if found:
        return found
    raise FileNotFoundError(
        "opencode binary not found: set OPENCODE_BIN, install /home/h/.opencode/bin/opencode, or add opencode to PATH"
    )


def validate_cli_support(
    opencode_bin: Optional[str] = None,
    *,
    env: Optional[dict[str, str]] = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> dict[str, Any]:
    """Validate required `opencode run` flags against the installed binary."""
    binary = opencode_bin or resolve_opencode_bin(env)
    help_proc = run(
        [binary, "run", "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    help_text = (help_proc.stdout or "") + "\n" + (help_proc.stderr or "")
    if help_proc.returncode != 0:
        safe = help_text.strip().splitlines()[:1]
        raise RuntimeError(f"opencode run --help failed (exit {help_proc.returncode}): {' '.join(safe)[:200]}")
    flags = {flag: (flag in help_text) for flag in _REQUIRED_HELP_FLAGS}
    missing = [flag for flag, present in flags.items() if not present]
    if missing:
        raise RuntimeError("opencode run help is missing required flags: " + ", ".join(missing))
    version_proc = run(
        [binary, "--version"],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    version = ""
    if version_proc.returncode == 0:
        version = (version_proc.stdout or version_proc.stderr or "").strip().splitlines()[0:1]
        version = version[0] if version else ""
    return {"opencode_bin": binary, "version": version, "flags": flags}


def build_argv(
    prompt: str,
    *,
    opencode_bin: Optional[str] = None,
    model: str = DEFAULT_MODEL,
    session_id: Optional[str] = None,
    extra_args: Optional[list[str]] = None,
    env: Optional[dict[str, str]] = None,
) -> list[str]:
    if not isinstance(prompt, str) or prompt == "":
        raise ValueError("prompt must be a non-empty string")
    binary = opencode_bin or resolve_opencode_bin(env)
    cmd = [binary, "run", "--standalone", "--format", "json", "--model", str(model)]
    if session_id:
        cmd.extend(["--session", str(session_id)])
    for arg in extra_args or []:
        cmd.append(str(arg))
    cmd.append(prompt)
    return cmd


def _popen_start_kwargs(platform_name: Optional[str] = None) -> dict[str, int | bool]:
    if _platform_name(platform_name) == "nt":
        flag = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200))
        return {"creationflags": flag}
    return {"start_new_session": True}


def _walk_session_ids(value: Any, out: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("sessionID", "session_id", "sessionId") and isinstance(item, str) and item.strip():
                sid = item.strip()
                if sid not in out:
                    out.append(sid)
            else:
                _walk_session_ids(item, out)
    elif isinstance(value, list):
        for item in value:
            _walk_session_ids(item, out)


def extract_session_ids_from_text(text: str) -> list[str]:
    out: list[str] = []
    for line in str(text).splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            _walk_session_ids(obj, out)
    if not out:
        for match in _SESSION_ID_RE.findall(str(text)):
            if match not in out:
                out.append(match)
    return out


def extract_session_ids_from_stdout(stdout_path: str | os.PathLike[str]) -> list[str]:
    try:
        text = Path(stdout_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return extract_session_ids_from_text(text)


def _write_run_meta(
    stdout_path: Path,
    *,
    cmd: list[str],
    cwd: Path,
    env: dict[str, str],
    prompt_chars: int,
    timeout_s: float,
) -> str:
    parent = os.environ
    diff_names = sorted(
        name for name, value in env.items() if parent.get(name) != value
    )
    meta = {
        "argv": list(cmd),
        "cwd": str(cwd),
        "env_diff_names": diff_names,
        "env_names": sorted(env.keys()),
        "prompt_chars": prompt_chars,
        "timeout_s": timeout_s,
        "shell": False,
    }
    path = Path(str(stdout_path) + ".meta.json")
    path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)


def _kill_pgid(
    pgid: Optional[int],
    *,
    grace_s: float = 0.5,
    platform_name: Optional[str] = None,
) -> None:
    if not pgid or int(pgid) <= 0:
        return
    pid = int(pgid)
    if _platform_name(platform_name) == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
                timeout=10,
                check=False,
            )
        except Exception:
            pass
        return
    try:
        own = os.getpgid(0)
    except OSError:
        own = -1
    if pid == own:
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        return
    deadline = time.monotonic() + max(0.0, grace_s)
    while time.monotonic() < deadline:
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return
        except OSError:
            break
        time.sleep(0.02)
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _terminate_process_tree(
    proc: Any,
    pgid: Optional[int],
    *,
    platform_name: Optional[str] = None,
) -> None:
    effective = _platform_name(platform_name)
    pid = int(getattr(proc, "pid", 0) or pgid or 0)
    if effective == "nt":
        _kill_pgid(pid, platform_name="nt")
        try:
            proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        return
    _kill_pgid(pgid or pid, platform_name="posix")
    try:
        proc.wait(timeout=2.0)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass


def run_headless(
    prompt: str,
    *,
    sandbox: Any,
    timeout_s: float = 300,
    model: str = DEFAULT_MODEL,
    session_id: Optional[str] = None,
    cwd: Optional[str | os.PathLike[str]] = None,
    extra_args: Optional[list[str]] = None,
) -> RunResult:
    env = dict(getattr(sandbox, "env", {}) or {})
    opencode_bin = resolve_opencode_bin(env)
    cmd = build_argv(
        prompt,
        opencode_bin=opencode_bin,
        model=model,
        session_id=session_id,
        extra_args=extra_args,
        env=env,
    )
    workdir = Path(cwd) if cwd is not None else Path(sandbox.workdir)
    logs_dir = Path(sandbox.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)

    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
    stdout_path = logs_dir / f"run-{stamp}.jsonl"
    stderr_path = logs_dir / f"run-{stamp}.stderr.log"
    started_at = _now_iso()
    started_mono = time.monotonic()
    timed_out = False
    exit_code: Optional[int] = None
    proc: Any = None
    pgid: Optional[int] = None

    start_kwargs: dict[str, Any] = {
        "cwd": str(workdir),
        "env": env,
        "shell": False,
        "close_fds": True,
        **_popen_start_kwargs(),
    }
    out_f = open(stdout_path, "wb")
    err_f = open(stderr_path, "wb")
    try:
        try:
            proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, **start_kwargs)
        except Exception:
            raise
        pgid = int(proc.pid)
        track_process = getattr(sandbox, "track_process", None)
        if callable(track_process):
            track_process(proc)
        elif callable(getattr(sandbox, "track_pgid", None)):
            sandbox.track_pgid(pgid)
        try:
            proc.wait(timeout=timeout_s)
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_process_tree(proc, pgid)
            exit_code = proc.returncode
    finally:
        try:
            out_f.flush()
        except Exception:
            pass
        try:
            err_f.flush()
        except Exception:
            pass
        out_f.close()
        err_f.close()

    ended_at = _now_iso()
    wall_ms = int((time.monotonic() - started_mono) * 1000)
    session_ids = extract_session_ids_from_stdout(stdout_path)
    if session_id and session_id not in session_ids:
        session_ids.append(session_id)
    _write_run_meta(
        stdout_path,
        cmd=cmd,
        cwd=workdir,
        env=env,
        prompt_chars=len(prompt),
        timeout_s=float(timeout_s),
    )
    return RunResult(
        exit_code=exit_code,
        timed_out=timed_out,
        wall_ms=wall_ms,
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        session_ids=session_ids,
        cmd=cmd,
        started_at=started_at,
        ended_at=ended_at,
        pgid=pgid,
    )


def _proc_owner_linux(port: int) -> str:
    inodes: set[str] = set()
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(name, "r", encoding="utf-8") as fh:
                next(fh, None)
                for line in fh:
                    parts = line.split()
                    if len(parts) < 10:
                        continue
                    local = parts[1]
                    state = parts[3]
                    inode = parts[9]
                    if state != "0A" or ":" not in local:
                        continue
                    _, port_hex = local.rsplit(":", 1)
                    try:
                        if int(port_hex, 16) == port:
                            inodes.add(inode)
                    except ValueError:
                        continue
        except OSError:
            continue
    if not inodes:
        return ""
    try:
        pids = [entry for entry in os.listdir("/proc") if entry.isdigit()]
    except OSError:
        pids = []
    owners: list[str] = []
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            entries = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in entries:
            try:
                target = os.readlink(f"{fd_dir}/{fd}")
            except OSError:
                continue
            if target.startswith("socket:[") and target.endswith("]"):
                inode = target[8:-1]
                if inode in inodes:
                    comm = ""
                    try:
                        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
                    except OSError:
                        pass
                    label = f"pid={pid}" + (f" comm={comm}" if comm else "") + f" inode={inode}"
                    if label not in owners:
                        owners.append(label)
                    break
        if owners:
            # One confirmed owner is enough; avoid scanning all pids needlessly.
            break
    return ", ".join(owners) if owners else "socket inode=" + ",".join(sorted(inodes))


def _proc_owner_windows(port: int) -> str:
    try:
        proc = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
    except Exception:
        return ""
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].upper().startswith("TCP") and "LISTENING" in line.upper():
            local = parts[1]
            if local.rsplit(":", 1)[-1] == str(port):
                return f"pid={parts[-1]}"
    return ""


def _port_owner(port: int) -> str:
    if os.name == "nt":
        return _proc_owner_windows(port)
    owner = _proc_owner_linux(port)
    if owner:
        return owner
    return ""


def ensure_port_free(port: int = 8080, *, host: str = "127.0.0.1") -> None:
    """Fail closed when *port* is occupied; never kills the owner."""
    port = int(port)
    targets: list[tuple[int, str]] = []
    if ":" in host:
        targets.append((socket.AF_INET6, host))
    else:
        targets.append((socket.AF_INET, host))
        if host == "127.0.0.1":
            targets.append((socket.AF_INET, "0.0.0.0"))
    busy = False
    for family, addr in targets:
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if os.name != "nt":
                # Ignore TIME_WAIT leftovers from a just-reaped server; a live
                # listener still makes bind fail with EADDRINUSE.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((addr, port))
        except OSError as exc:
            if exc.errno in (errno.EADDRINUSE, errno.EACCES):
                busy = True
            else:
                raise
        finally:
            sock.close()
    if busy:
        owner = _port_owner(port)
        raise PortBusyError(port, owner or "unknown owner")


def teardown_run(
    run_result: Optional[RunResult],
    *,
    port: int = 8080,
    sandbox: Any = None,
) -> None:
    """Reap the run's process group/tree, then verify *port* is free."""
    pgid = getattr(run_result, "pgid", None) if run_result is not None else None
    if pgid is not None:
        _kill_pgid(pgid)
        if sandbox is not None:
            untrack = getattr(sandbox, "untrack_pgid", None)
            if callable(untrack):
                untrack(int(pgid))
    elif sandbox is not None:
        for tracked in list(getattr(sandbox, "pgids", [])):
            _kill_pgid(tracked)
        try:
            sandbox.pgids.clear()
        except Exception:
            pass
    # Give the OS a brief moment to release the port after SIGKILL.
    deadline = time.monotonic() + 0.5
    last_exc: Optional[Exception] = None
    while True:
        try:
            ensure_port_free(port)
            return
        except PortBusyError as exc:
            last_exc = exc
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def teardown_port_started_by_sandbox(sandbox: Any, *, port: int = 8080) -> None:
    """Kill every sandbox-tracked process group, then verify *port* is free."""
    for pgid in list(getattr(sandbox, "pgids", [])):
        _kill_pgid(pgid)
    try:
        sandbox.pgids.clear()
    except Exception:
        pass
    deadline = time.monotonic() + 0.5
    while True:
        try:
            ensure_port_free(port)
            return
        except PortBusyError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)
