"""Isolated sandbox provisioning for the harness RL layer.

Standard library only. A sandbox is a throw-away directory tree under
/tmp/opencode/harness-rl/<safe-trial-id> on POSIX (tempfile fallback on
Windows) holding an isolated copy of the OpenCode config, an isolated SQLite
database seeded with auth rows only, an isolated board directory, logs, a
workdir (optionally pre-populated from a fixture), and a localhost memo stub.
The source repo_dir and the live database are only ever read, never written.
"""
from __future__ import annotations

import os
import platform
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import quote

try:  # package import (optimization.harness.sandbox) or script-style import
    from . import memo_stub as memo_stub_mod
    from .memo_stub import MemoStub
except ImportError:  # pragma: no cover - exercised when imported as top-level module
    import memo_stub as memo_stub_mod  # type: ignore
    from memo_stub import MemoStub  # type: ignore

POSIX_BASE = Path("/tmp/opencode/harness-rl")

CONFIG_FILE_ENTRIES = (
    "opencode.json",
    "billion-context.json",
    "cli.json",
    "README.md",
    "LICENSE",
)
CONFIG_DIR_ENTRIES = (
    "agents",
    "plugins",
    "skills",
    "commands",
    "scripts",
    "optimization",
    "docs",
    "references",
    "assets",
)
EXCLUDED_NAMES = {
    ".git",
    ".gitignore",
    "service.json",
    ".memo-sync.json",
    ".cache",
    "cache",
    "caches",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
}
AUTH_TABLES = (
    "migration",
    "credential",
    "account",
    "account_state",
    "control_account",
)
ESSENTIAL_ENV_PASSTHROUGH = (
    "PATH",
    "SystemRoot",
    "SYSTEMROOT",
    "COMSPEC",
    "PATHEXT",
    "WINDIR",
    "TEMP",
    "TMP",
    "TMPDIR",
    "TERM",
    "LANG",
    "LC_ALL",
    "TZ",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "all_proxy",
    "OPENCODE_BIN",
)


class SandboxError(RuntimeError):
    """Raised when sandbox provisioning or cleanup cannot proceed safely."""


@dataclass
class Sandbox:
    root: Path
    home: Path
    config_dir: Path
    workdir: Path
    board_dir: Path
    logs_dir: Path
    db_path: Path
    env: dict[str, str]
    memo_stub: MemoStub
    trial_id: str
    board_root: str
    repo_dir: str
    created_at_ms: int
    keep: bool = False
    pgids: list[int] = field(default_factory=list)
    processes: list[subprocess.Popen[Any]] = field(default_factory=list)
    credential_mode: str = "none"
    credential_info: dict[str, Any] = field(default_factory=dict)
    xdg_dirs: dict[str, str] = field(default_factory=dict)

    @property
    def pgid(self) -> Optional[int]:
        return self.pgids[-1] if self.pgids else None

    def track_pgid(self, pgid: int) -> int:
        if pgid and int(pgid) not in self.pgids:
            self.pgids.append(int(pgid))
        return int(pgid)

    def track_process(self, proc: subprocess.Popen[Any]) -> subprocess.Popen[Any]:
        if proc not in self.processes:
            self.processes.append(proc)
        try:
            self.track_pgid(int(proc.pid))
        except Exception:
            pass
        return proc

    def untrack_pgid(self, pgid: int) -> None:
        try:
            self.pgids.remove(int(pgid))
        except ValueError:
            pass

    def env_diff_names(self) -> list[str]:
        """Names only; values are never logged or reported."""
        return sorted(self.env.keys())


def safe_trial_id(trial_id: str) -> str:
    raw = str(trial_id or "").strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).replace("..", ".")
    cleaned = cleaned.strip(".-_")
    if not cleaned:
        cleaned = "trial"
    return cleaned[:80]


def _platform_name(platform_name: Optional[str] = None) -> str:
    if platform_name is not None:
        return platform_name
    return "nt" if os.name == "nt" else "posix"


def sandbox_root_for(trial_id: str, *, platform_name: Optional[str] = None) -> Path:
    safe = safe_trial_id(trial_id)
    if _platform_name(platform_name) == "nt":
        base = Path(tempfile.gettempdir()) / "harness-rl"
    else:
        base = POSIX_BASE
    return base / safe


def _rmtree_force(path: Path) -> None:
    if not path.exists():
        return

    def onerror(func: Any, p: str, exc_info: Any) -> None:
        try:
            os.chmod(p, 0o700)
        except OSError:
            pass
        try:
            func(p)
        except OSError:
            pass

    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    else:
        shutil.rmtree(path, onerror=onerror)


def _ignore_excluded(directory: str, names: Iterable[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        if name in EXCLUDED_NAMES or name.endswith(".log") or name.endswith(".bak"):
            ignored.add(name)
        elif name.startswith("__pycache__"):
            ignored.add(name)
    return ignored


def _copy_config(repo_dir: Path, config_dir: Path) -> list[str]:
    copied: list[str] = []
    config_dir.mkdir(parents=True, exist_ok=True)
    for name in CONFIG_FILE_ENTRIES:
        src = repo_dir / name
        if src.is_file():
            dst = config_dir / name
            shutil.copy2(src, dst)
            copied.append(name)
    for name in CONFIG_DIR_ENTRIES:
        src = repo_dir / name
        if src.is_dir():
            dst = config_dir / name
            if dst.exists():
                _rmtree_force(dst)
            shutil.copytree(
                src,
                dst,
                symlinks=False,
                ignore=_ignore_excluded,
                copy_function=shutil.copy2,
                dirs_exist_ok=True,
            )
            copied.append(name + "/")
    return copied


def _copy_fixture(fixture_dir: Optional[str | os.PathLike[str]], workdir: Path) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    if fixture_dir is None:
        return
    src = Path(fixture_dir)
    if not src.exists():
        raise SandboxError(f"fixture_dir does not exist: {src}")
    if src.is_file():
        shutil.copy2(src, workdir / src.name)
        return
    shutil.copytree(src, workdir, dirs_exist_ok=True, copy_function=shutil.copy2)


def find_live_auth_db() -> Optional[Path]:
    """Locate the live OpenCode database read-only. Never modified."""
    override = os.environ.get("HARNESS_AUTH_DB")
    if override:
        p = Path(override).expanduser()
        return p if p.is_file() else None
    candidates = [Path.home() / ".local" / "share" / "opencode" / "opencode.db"]
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        candidates.append(Path(xdg).expanduser() / "opencode" / "opencode.db")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _sqlite_uri(path: Path, query: str = "mode=ro") -> str:
    return f"file:{quote(str(path.resolve()), safe='/')}?{query}"


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _sqlite_tables(con: sqlite3.Connection) -> list[str]:
    rows = con.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
    ).fetchall()
    return [str(r[0]) for r in rows]


def _sqlite_columns(con: sqlite3.Connection, table: str) -> list[str]:
    rows = con.execute(f"pragma table_info({_quote_ident(table)})").fetchall()
    return [str(r[1]) for r in rows]


def _copy_rows(src: sqlite3.Connection, dst: sqlite3.Connection, table: str, *, where: str = "", params: tuple[Any, ...] = ()) -> int:
    src_tables = set(_sqlite_tables(src))
    if table not in src_tables:
        return 0
    cols = _sqlite_columns(src, table)
    if not cols:
        return 0
    col_list = ", ".join(_quote_ident(c) for c in cols)
    placeholders = ", ".join("?" for _ in cols)
    sql = f"select {col_list} from {_quote_ident(table)}"
    if where:
        sql += f" where {where}"
    try:
        rows = src.execute(sql, params).fetchall()
    except sqlite3.Error:
        return 0
    if not rows:
        return 0
    insert = f"insert or ignore into {_quote_ident(table)} ({col_list}) values ({placeholders})"
    dst.executemany(insert, rows)
    return len(rows)


def _copy_schema_and_auth(src_path: Path, dst_path: Path) -> dict[str, Any]:
    """Create a compact DB with full schema + auth/migration rows only."""
    src = sqlite3.connect(_sqlite_uri(Path(src_path), "mode=ro"), uri=True, timeout=5.0)
    src.row_factory = None
    try:
        tables = set(_sqlite_tables(src))
        if "migration" not in tables or "credential" not in tables:
            raise SandboxError("live DB lacks migration/credential tables; cannot seed schema+auth")
        objects = src.execute(
            "select type, name, sql from sqlite_master "
            "where sql is not null and name not like 'sqlite_%' "
            "order by case type when 'table' then 0 when 'index' then 1 "
            "when 'view' then 2 when 'trigger' then 3 else 4 end, rowid"
        ).fetchall()
        user_version = int(src.execute("pragma user_version").fetchone()[0])
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if dst_path.exists():
            dst_path.unlink()
        dst = sqlite3.connect(str(dst_path))
        try:
            dst.execute("pragma foreign_keys=OFF")
            dst.execute("pragma journal_mode=DELETE")
            for typ, name, sql in objects:
                stmt = str(sql).strip()
                if not stmt:
                    continue
                try:
                    dst.execute(stmt)
                except sqlite3.Error as exc:
                    # Ignore only ancillary objects (index/trigger/view) that
                    # cannot be recreated; required tables must succeed.
                    if str(typ).lower() == "table":
                        raise SandboxError(f"schema copy failed for table {name}: {exc}") from exc
            copied: dict[str, int] = {}
            for table in AUTH_TABLES:
                copied[table] = _copy_rows(src, dst, table)
            if copied.get("credential", 0) < 1:
                raise SandboxError("live DB has no credential rows to seed")
            if copied.get("migration", 0) < 1:
                raise SandboxError("live DB has no migration rows to seed")
            if user_version:
                dst.execute(f"pragma user_version={int(user_version)}")
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()
    try:
        os.chmod(dst_path, 0o600)
    except OSError:
        pass
    return {
        "mode": "schema_auth",
        "source": str(src_path),
        "credential_rows": copied.get("credential", 0),
        "migration_rows": copied.get("migration", 0),
        "tables": len(tables),
        "size_bytes": dst_path.stat().st_size,
    }


def _copy_backup_prune(src_path: Path, dst_path: Path) -> dict[str, Any]:
    """Fallback: safe sqlite online backup then prune session/trace rows."""
    src = sqlite3.connect(_sqlite_uri(Path(src_path), "mode=ro"), uri=True, timeout=5.0)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    if dst_path.exists():
        dst_path.unlink()
    dst = sqlite3.connect(str(dst_path))
    try:
        src.backup(dst)
        dst.execute("pragma foreign_keys=OFF")
        tables = set(_sqlite_tables(dst))
        prune_order = [
            "session_part",
            "session_message",
            "session_inbox",
            "session_asset",
            "blob_ref_v2",
            "blob_ref",
            "codemode_repl_session",
            "job",
            "session_v2",
            "event",
            "event_sequence",
        ]
        deleted: dict[str, int] = {}
        for table in prune_order:
            if table in tables:
                try:
                    cur = dst.execute(f"delete from {_quote_ident(table)}")
                    deleted[table] = cur.rowcount if cur.rowcount is not None else 0
                except sqlite3.Error:
                    deleted[table] = 0
        if "kv" in tables:
            try:
                dst.execute("delete from kv where key like 'mcp/%'")
            except sqlite3.Error:
                pass
        dst.commit()
        try:
            dst.execute("vacuum")
        except sqlite3.Error:
            pass
        cred_count = 0
        if "credential" in tables:
            cred_count = int(dst.execute("select count(*) from credential").fetchone()[0])
        migration_count = 0
        if "migration" in tables:
            migration_count = int(dst.execute("select count(*) from migration").fetchone()[0])
        if cred_count < 1:
            raise SandboxError("backup fallback found no credential rows")
    finally:
        dst.close()
        src.close()
    try:
        os.chmod(dst_path, 0o600)
    except OSError:
        pass
    return {
        "mode": "backup_prune",
        "source": str(src_path),
        "credential_rows": cred_count,
        "migration_rows": migration_count,
        "deleted": deleted,
        "size_bytes": dst_path.stat().st_size,
    }


def seed_auth_db(dst_path: Path, *, source_db: Optional[Path] = None) -> tuple[str, dict[str, Any]]:
    """Seed an isolated DB from live auth schema. Returns (mode, info)."""
    src = Path(source_db) if source_db is not None else find_live_auth_db()
    if src is None:
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if not dst_path.exists():
            con = sqlite3.connect(str(dst_path))
            try:
                con.execute("pragma journal_mode=DELETE")
                con.commit()
            finally:
                con.close()
        return "none", {"mode": "none", "source": None, "credential_rows": 0}
    if not Path(src).is_file():
        raise SandboxError("auth source database not found")
    errors: list[str] = []
    try:
        info = _copy_schema_and_auth(Path(src), dst_path)
        return "schema_auth", info
    except Exception as exc:  # try safe backup fallback
        errors.append(f"schema_auth: {exc}")
    try:
        info = _copy_backup_prune(Path(src), dst_path)
        info["fallback_from"] = errors
        return "backup_prune", info
    except Exception as exc:
        errors.append(f"backup_prune: {exc}")
        raise SandboxError("auth seeding failed: " + "; ".join(errors)) from exc


def _build_env(
    root: Path,
    *,
    config_dir: Path,
    db_path: Path,
    board_dir: Path,
    board_root: str,
    memo_endpoint: str,
    memo_token: str,
    home: Path,
    xdg: dict[str, str],
) -> dict[str, str]:
    env: dict[str, str] = {}
    for name in ESSENTIAL_ENV_PASSTHROUGH:
        if name in os.environ and os.environ[name] != "":
            env[name] = os.environ[name]
    if "PATH" not in env:
        env["PATH"] = os.defpath
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": xdg["config"],
        "XDG_DATA_HOME": xdg["data"],
        "XDG_CACHE_HOME": xdg["cache"],
        "XDG_STATE_HOME": xdg["state"],
        "OPENCODE_CONFIG": str(config_dir / "opencode.json"),
        "OPENCODE_CONFIG_DIR": str(config_dir),
        "OPENCODE_DB": str(db_path),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_BOARD_DIR": str(board_dir),
        "OPENCODE_BOARD_ROOT": board_root,
        "BOARD_ADMISSION_LOG": str(board_dir / "admission.log"),
        "BOARD_HOOK_TRACE_LOG": str(board_dir / "hook-trace.log"),
        "MEMO_ENDPOINT": memo_endpoint,
        "MEMO_TOKEN": memo_token,
    })
    if os.name == "nt" or platform.system() == "Windows":
        env.setdefault("USERPROFILE", str(home))
        env.setdefault("SystemRoot", os.environ.get("SystemRoot", r"C:\Windows"))
    # Keep root referenced for callers/debug; env values intentionally point
    # only inside the sandbox root.
    env["HARNESS_SANDBOX_ROOT"] = str(root)
    return env


def provision_sandbox(
    repo_dir: str | os.PathLike[str],
    trial_id: str,
    fixture_dir: Optional[str | os.PathLike[str]] = None,
    *,
    keep: bool = False,
) -> Sandbox:
    repo = Path(repo_dir).resolve()
    if not repo.is_dir():
        raise SandboxError(f"repo_dir is not a directory: {repo}")
    safe_id = safe_trial_id(trial_id)
    root = sandbox_root_for(safe_id)
    base = root.parent
    if root == base or base not in root.parents:
        raise SandboxError(f"refusing unsafe sandbox root: {root}")
    if root.exists():
        _rmtree_force(root)
    root.mkdir(parents=True, exist_ok=True)

    started_stub: Optional[MemoStub] = None
    try:
        home = root / "home"
        config_dir = home / ".config" / "opencode"
        workdir = root / "work"
        board_dir = root / "board"
        logs_dir = root / "logs"
        data_dir = root / "data"
        db_path = data_dir / "opencode.db"
        xdg = {
            "config": str(root / "xdg" / "config"),
            "data": str(root / "xdg" / "data"),
            "cache": str(root / "xdg" / "cache"),
            "state": str(root / "xdg" / "state"),
        }
        for d in (home, config_dir, workdir, board_dir, logs_dir, data_dir, *(Path(v) for v in xdg.values())):
            d.mkdir(parents=True, exist_ok=True)

        _copy_config(repo, config_dir)
        _copy_fixture(fixture_dir, workdir)

        token = "harness-test-" + secrets.token_hex(12)
        stub = MemoStub(
            log_path=logs_dir / "memo-requests.jsonl",
            state_path=logs_dir / "memo-stub-state.json",
            token=token,
        ).start()
        started_stub = stub

        credential_mode, credential_info = seed_auth_db(db_path)
        board_root = safe_id
        env = _build_env(
            root,
            config_dir=config_dir,
            db_path=db_path,
            board_dir=board_dir,
            board_root=board_root,
            memo_endpoint=stub.url,
            memo_token=token,
            home=home,
            xdg=xdg,
        )
        return Sandbox(
            root=root,
            home=home,
            config_dir=config_dir,
            workdir=workdir,
            board_dir=board_dir,
            logs_dir=logs_dir,
            db_path=db_path,
            env=env,
            memo_stub=stub,
            trial_id=safe_id,
            board_root=board_root,
            repo_dir=str(repo),
            created_at_ms=int(time.time() * 1000),
            keep=keep,
            credential_mode=credential_mode,
            credential_info=credential_info,
            xdg_dirs=xdg,
        )
    except Exception:
        if started_stub is not None:
            try:
                started_stub.stop()
            except Exception:
                pass
        _rmtree_force(root)
        raise


def reset_workdir(sandbox: Sandbox, fixture_dir: Optional[str | os.PathLike[str]] = None) -> Path:
    root = Path(sandbox.root).resolve()
    workdir = Path(sandbox.workdir).resolve()
    if root != workdir and root not in workdir.parents:
        raise SandboxError(f"refusing to reset workdir outside sandbox: {workdir}")
    _rmtree_force(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    _copy_fixture(fixture_dir, workdir)
    return workdir


def _kill_pgid(pgid: int, *, grace_s: float = 0.5) -> None:
    if pgid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pgid), "/T", "/F"],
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
    if pgid == own:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        return
    deadline = time.monotonic() + max(0.0, grace_s)
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return
        except OSError:
            break
        time.sleep(0.02)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _pids_with_env_marker(
    env_entry: bytes,
    *,
    proc_root: Path = Path("/proc"),
) -> list[int]:
    """Return numeric /proc PIDs whose environment contains env_entry."""
    if not proc_root.is_dir():
        return []
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return []
    own = os.getpid()
    pids: list[int] = []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == own:
            continue
        try:
            raw = (entry / "environ").read_bytes()
        except OSError:
            continue
        if env_entry in raw.split(b"\0"):
            pids.append(pid)
    return sorted(pids)


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return True
    try:
        state = raw.rsplit(")", 1)[1].split()[0]
    except (IndexError, ValueError):
        return True
    return state != "Z"


def _kill_scope_processes(root: Path, *, grace_s: float = 1.0) -> None:
    """Kill detached processes that inherited this sandbox's environment.

    The billion-context helper can outlive its opencode parent and flush
    state under the sandbox XDG dirs after cleanup. The env marker is unique
    to this sandbox root, so only processes spawned with sandbox env match.
    """
    if os.name == "nt" or not Path("/proc").is_dir():
        return
    marker = f"HARNESS_SANDBOX_ROOT={root}".encode()
    pids = _pids_with_env_marker(marker)
    if not pids:
        return
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    deadline = time.monotonic() + max(0.0, grace_s)
    while time.monotonic() < deadline:
        pids = [pid for pid in pids if _process_alive(pid)]
        if not pids:
            return
        time.sleep(0.02)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    for pid in _pids_with_env_marker(marker):
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def cleanup_sandbox(sandbox: Sandbox, keep: bool = False) -> None:
    stub = getattr(sandbox, "memo_stub", None)
    if stub is not None:
        try:
            stub.stop()
        except Exception:
            pass
    pgids: list[int] = []
    for pgid in list(getattr(sandbox, "pgids", [])):
        if pgid not in pgids:
            pgids.append(pgid)
    for proc in list(getattr(sandbox, "processes", [])):
        try:
            if getattr(proc, "pid", None) and int(proc.pid) not in pgids:
                pgids.append(int(proc.pid))
        except Exception:
            pass
    for pgid in pgids:
        _kill_pgid(pgid, grace_s=0.5)
    for proc in list(getattr(sandbox, "processes", [])):
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass
    sandbox.pgids.clear()
    sandbox.processes.clear()
    root = Path(sandbox.root)
    if root.name == safe_trial_id(sandbox.trial_id):
        _kill_scope_processes(root)
        if not keep:
            _rmtree_force(root)
