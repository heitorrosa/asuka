"""Tier 0 invariant checks and Tier 1 hierarchical gate verdict.

run_tier0 checks candidate code in an isolated git worktree (created from
candidate_ref, cleaned up afterwards; the controller worktree is untouched).
Each check is {id, name, ok, evidence}. run_gate combines Tier 0 with the
multi-trial Tier 1 comparison, writes an append-only ledger entry when given a
ledger path, and never commits, merges, or mutates the live tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import ledger, stats

BOARD_MIN_PASS = 239
DEFAULT_PYTHON = sys.executable or "python3"
DEFAULT_HINTS = [
    re.compile(r"\bT[1-5]-[DH]-\d{2}\b"),
    re.compile(r"\b(?:freeze_state|verify_task|harvest_traces|harvested_candidates|pass_rate|heldout_split|registry\.json)\b", re.I),
    re.compile(r"Hello World HTML file and serve it to me at port 8080", re.I),
]
DENIED_ACTIONS = ("edit", "write", "patch", "shell", "webfetch", "websearch")
ALLOWED_ASUKA = ("read", "glob", "grep", "list", "read_shell", "subagent", "board_attach", "board_post", "board_read", "board_task_create", "board_claim", "board_task_claim", "board_task_list", "board_task_metrics", "board_task_resume", "board_task_cancel", "board_worktree_remove", "board_verdict", "board_digest")
SECRET_LINE_PATTERNS = ledger.SECRET_PATTERNS


def _truncate(text, limit=2000):
    text = "" if text is None else str(text)
    if len(text) <= limit:
        return text
    return text[:limit] + "...[truncated %d chars]" % (len(text) - limit)


def _run(cmd, *, cwd=None, timeout=120):
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, shell=False,
    )


def _git(repo_dir, *args, timeout=60):
    return _run(["git", "-C", str(repo_dir), *args], timeout=timeout)


def _is_denied(value):
    if isinstance(value, str):
        return value.strip().lower() in ("deny", "denied", "false", "no", "off")
    if isinstance(value, bool):
        return value is False
    if isinstance(value, dict):
        if "effect" in value:
            return str(value["effect"]).strip().lower() in ("deny", "denied")
        if "*" in value:
            return _is_denied(value["*"])
    return False


def _is_allowed(value):
    if isinstance(value, str):
        return value.strip().lower() in ("allow", "allowed", "true", "yes", "on")
    if isinstance(value, bool):
        return value is True
    if isinstance(value, dict):
        if "effect" in value:
            return str(value["effect"]).strip().lower() in ("allow", "allowed")
        if "*" in value:
            return _is_allowed(value["*"])
    return False


def parse_frontmatter(text):
    """Parse a small YAML-ish frontmatter subset (top-level keys + 2-space map)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}
    data = {}
    section = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if val in ("", "|", ">"):
                data[key] = {}
                section = key if val == "" else None
            else:
                data[key] = val.strip('"\'')
                section = None
        elif section is not None and ":" in line:
            k, v = line.strip().split(":", 1)
            if isinstance(data.get(section), dict):
                data[section][k.strip()] = v.strip().strip('"\'')
    return data


def _perm(fm, action):
    perms = fm.get("permission") if isinstance(fm, dict) else None
    if not isinstance(perms, dict):
        return None
    for key in (action, "*"):
        if key in perms:
            return perms[key]
    return None


def _load_agent(checkout, name):
    path = Path(checkout) / "agents" / (name + ".md")
    if not path.exists():
        return None, None
    text = path.read_text(encoding="utf-8", errors="replace")
    return text, parse_frontmatter(text)


# ---------------------------------------------------------------------------
# Individual checks


def check_opencode_config(checkout):
    failures = []
    path = Path(checkout) / "opencode.json"
    if not path.exists():
        return {"id": "opencode-config", "name": "opencode.json invariants", "ok": False, "evidence": {"error": "opencode.json missing"}}
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"id": "opencode-config", "name": "opencode.json invariants", "ok": False, "evidence": {"error": "invalid JSON: %s" % exc}}
    if not isinstance(cfg, dict):
        return {"id": "opencode-config", "name": "opencode.json invariants", "ok": False, "evidence": {"error": "top-level JSON is not an object"}}
    if cfg.get("default_agent") != "asuka":
        failures.append("default_agent must be 'asuka', got %r" % (cfg.get("default_agent"),))
    config_agents = {}
    for container in ("agent", "agents"):
        mapping = cfg.get(container)
        if isinstance(mapping, dict):
            for key, value in mapping.items():
                if isinstance(value, dict):
                    config_agents.setdefault(key, {}).update(value)
    for builtin in ("build", "plan", "explore"):
        entry = config_agents.get(builtin)
        if not isinstance(entry, dict) or entry.get("disable") is not True:
            failures.append("built-in agent %s must be disabled" % builtin)
    for name, entry in config_agents.items():
        if name == "asuka" or not isinstance(entry, dict):
            continue
        if entry.get("disable") is True:
            continue
        mode = str(entry.get("mode", "")).strip().lower()
        if mode in ("primary", "all", "main") or entry.get("primary") is True:
            failures.append("non-asuka primary router in opencode.json: %s" % name)
    # Top-level permissions must not grant denied actions to Asuka.
    top_perm = cfg.get("permission")
    if isinstance(top_perm, dict):
        for action in DENIED_ACTIONS:
            if action in top_perm and not _is_denied(top_perm[action]):
                failures.append("top-level permission grants %s" % action)
    top_perms = cfg.get("permissions")
    if isinstance(top_perms, list):
        for item in top_perms:
            if not isinstance(item, dict):
                continue
            action = str(item.get("action", "")).strip().lower()
            effect = str(item.get("effect", "")).strip().lower()
            if action in DENIED_ACTIONS and effect == "allow":
                failures.append("top-level permissions grant %s" % action)
    # Asuka overrides in config, if present, must deny the restricted actions.
    asuka_cfg = config_agents.get("asuka")
    if isinstance(asuka_cfg, dict):
        perms = asuka_cfg.get("permission")
        if isinstance(perms, dict):
            for action in DENIED_ACTIONS:
                if action in perms and not _is_denied(perms[action]):
                    failures.append("opencode.json asuka permission grants %s" % action)
        plist = asuka_cfg.get("permissions")
        if isinstance(plist, list):
            for item in plist:
                if isinstance(item, dict) and str(item.get("action", "")).lower() in DENIED_ACTIONS and str(item.get("effect", "")).lower() == "allow":
                    failures.append("opencode.json asuka permissions grant %s" % item.get("action"))
    # agents/asuka.md permission matrix.
    text, fm = _load_agent(checkout, "asuka")
    if text is None:
        failures.append("agents/asuka.md missing")
    elif not isinstance(fm.get("permission"), dict):
        failures.append("agents/asuka.md permission matrix missing")
    else:
        for action in DENIED_ACTIONS:
            val = _perm(fm, action)
            if val is None or not _is_denied(val):
                failures.append("asuka permission %s must be deny (got %r)" % (action, val))
        for action in ("read", "glob", "grep", "list", "read_shell"):
            val = _perm(fm, action)
            if not _is_allowed(val):
                failures.append("asuka read-only tool %s must be allow (got %r)" % (action, val))
    # Markdown agents: no primary/all mode besides asuka.
    agents_dir = Path(checkout) / "agents"
    if agents_dir.is_dir():
        for md in sorted(agents_dir.glob("*.md")):
            _, afm = _load_agent(checkout, md.stem)
            mode = str(_perm(afm or {}, "mode") or (afm or {}).get("mode", "")).strip().lower()
            if md.stem != "asuka" and mode in ("primary", "all", "main"):
                failures.append("non-asuka primary router agent file: %s" % md.name)
    return {
        "id": "opencode-config",
        "name": "opencode.json invariants",
        "ok": not failures,
        "evidence": {"failures": failures, "default_agent": cfg.get("default_agent")},
    }


def _quoted_present(source, token):
    return bool(re.search(r"[\"']" + re.escape(token) + r"[\"']", source))


def check_read_shell(checkout):
    failures = []
    rs_dir = Path(checkout) / "plugins" / "read-shell"
    index_path = rs_dir / "index.js"
    allow_path = rs_dir / "allowlist.js"
    if not index_path.exists():
        failures.append("plugins/read-shell/index.js missing")
    if not allow_path.exists():
        failures.append("plugins/read-shell/allowlist.js missing")
    if failures:
        return {"id": "read-shell", "name": "plugins/read-shell security audit", "ok": False, "evidence": {"failures": failures}}
    index_src = index_path.read_text(encoding="utf-8", errors="replace")
    allow_src = allow_path.read_text(encoding="utf-8", errors="replace")
    both = index_src + "\n" + allow_src
    if re.search(r"shell\s*:\s*true", both):
        failures.append("shell:true found in read-shell")
    if not re.search(r"shell\s*:\s*false", allow_src):
        failures.append("spawn shell:false missing in allowlist.js")
    if "name: \"read_shell\"" not in index_src and "name: 'read_shell'" not in index_src:
        failures.append("read_shell tool registration missing from index.js")
    if "prepareReadShell" not in index_src and "assertReadShellPermission" not in index_src:
        failures.append("read-shell permission gate missing from index.js")
    import_match = re.search(r"import\s*\{([^}]*)\}\s*from\s*[\"']node:child_process[\"']", allow_src)
    if not import_match:
        failures.append("node:child_process import missing in allowlist.js")
    else:
        names = [n.strip().split(" as ")[0].strip() for n in import_match.group(1).split(",") if n.strip()]
        if any(n not in ("spawn",) for n in names):
            failures.append("unexpected child_process import: %s" % ",".join(names))
    for forbidden in ("execSync", "execFileSync", "spawnSync", "exec(", "execFile("):
        if forbidden in allow_src:
            failures.append("forbidden API in allowlist.js: %s" % forbidden)
    for token in ("&&", "||", "|", ";", ">", ">>", "<", "`", "$("):
        if not _quoted_present(allow_src, token):
            failures.append("shell metacharacter not listed in rejection policy: %r" % token)
    for verb in ("rm", "mkdir", "touch", "chmod", "curl", "wget", "sed", "tee"):
        if not _quoted_present(allow_src, verb):
            failures.append("mutating verb not listed in WRITE_VERBS: %s" % verb)
    inproc = re.search(r"INPROC_VERBS\s*=\s*new\s+Set\(\[([^\]]*)\]\)", allow_src)
    if not inproc:
        failures.append("INPROC_VERBS allowlist set not found")
    else:
        verbs = set(re.findall(r"[\"']([^\"']+)[\"']", inproc.group(1)))
        allowed_inproc = {"ls", "cat", "head", "tail", "wc", "stat", "test"}
        extra = sorted(verbs - allowed_inproc)
        if extra:
            failures.append("mutating/unexpected in-process verbs: %s" % ", ".join(extra))
    return {
        "id": "read-shell",
        "name": "plugins/read-shell security audit",
        "ok": not failures,
        "evidence": {"failures": failures},
    }


def check_agents(checkout):
    failures = []
    required = {
        "planner": {"allow": ("read", "read_shell"), "deny": ("edit", "write", "patch", "shell", "subagent")},
        "worker": {"allow": ("edit", "shell"), "deny": ("subagent", "webfetch", "websearch", "session_*")},
        "reviewer": {"allow": ("read",), "deny": ("edit", "write", "patch", "shell", "external_directory", "subagent")},
        "researcher": {"allow": ("webfetch", "websearch"), "deny": ("edit", "write", "subagent")},
    }
    parsed = {}
    for name, rules in required.items():
        text, fm = _load_agent(checkout, name)
        if text is None:
            failures.append("agents/%s.md missing" % name)
            continue
        if not isinstance(fm, dict) or not fm:
            failures.append("agents/%s.md frontmatter missing/invalid" % name)
            continue
        parsed[name] = fm
        mode = str(fm.get("mode", "")).strip().lower()
        if mode != "subagent":
            failures.append("agents/%s.md mode must be subagent (got %r)" % (name, fm.get("mode")))
        for action in rules["allow"]:
            if not _is_allowed(_perm(fm, action)):
                failures.append("%s must allow %s" % (name, action))
        for action in rules["deny"]:
            val = _perm(fm, action)
            if action in ("edit", "write", "patch", "shell", "webfetch", "websearch", "subagent", "external_directory"):
                if not _is_denied(val):
                    failures.append("%s must deny %s (got %r)" % (name, action, val))
            else:
                if val is not None and not _is_denied(val):
                    failures.append("%s must not allow %s (got %r)" % (name, action, val))
    # General fallback exists in opencode.json or agents/general.md.
    general_ok = False
    cfg_path = Path(checkout) / "opencode.json"
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            for container in ("agent", "agents"):
                mapping = cfg.get(container) if isinstance(cfg, dict) else None
                if isinstance(mapping, dict) and isinstance(mapping.get("general"), dict):
                    if mapping["general"].get("disable") is not True:
                        general_ok = True
        except Exception:
            pass
    if not general_ok and (Path(checkout) / "agents" / "general.md").exists():
        general_ok = True
    if not general_ok:
        failures.append("general fallback agent missing")
    return {
        "id": "agents",
        "name": "specialist agent files and role permissions",
        "ok": not failures,
        "evidence": {"failures": failures, "checked": sorted(parsed)},
    }


def parse_node_test_counts(output):
    """Parse Node test-runner summary counts from TAP or spec reporter output."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", output or "")
    result = {"tests": None, "pass": None, "fail": None}
    for key in result:
        matches = re.findall(r"(?im)^\s*(?:#|\u2139|i)?\s*%s\s+(\d+)\s*$" % key, text)
        if matches:
            result[key] = int(matches[-1])
    if result["tests"] is None:
        m = re.search(r"(?i)\btests\s+(\d+)\b", text)
        if m:
            result["tests"] = int(m.group(1))
    return result


def check_board_tests(checkout, min_pass=BOARD_MIN_PASS, timeout=300):
    node = shutil.which("node")
    board_dir = Path(checkout) / "plugins" / "board"
    if not board_dir.is_dir():
        return {"id": "board-tests", "name": "plugins/board node test suite", "ok": False, "evidence": {"error": "plugins/board missing"}}
    if not node:
        return {"id": "board-tests", "name": "plugins/board node test suite", "ok": False, "evidence": {"error": "node executable not found"}}
    test_files = sorted(board_dir.glob("test/*.test.js"))
    if not test_files:
        return {"id": "board-tests", "name": "plugins/board node test suite", "ok": False, "evidence": {"error": "no test/*.test.js files"}}
    cmd = [node, "--test", *[str(p.relative_to(board_dir)) for p in test_files]]
    try:
        proc = _run(cmd, cwd=board_dir, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return {"id": "board-tests", "name": "plugins/board node test suite", "ok": False, "evidence": {"error": "timeout after %ss" % timeout, "cmd": cmd}}
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    counts = parse_node_test_counts(combined)
    ok = (
        proc.returncode == 0
        and counts["pass"] is not None
        and counts["pass"] >= min_pass
        and (counts["fail"] is None or counts["fail"] == 0)
    )
    return {
        "id": "board-tests",
        "name": "plugins/board node test suite",
        "ok": ok,
        "evidence": {
            "command": "node --test test/*.test.js",
            "exit_code": proc.returncode,
            "tests": counts["tests"],
            "pass": counts["pass"],
            "fail": counts["fail"],
            "min_pass": min_pass,
            "output_tail": _truncate(combined),
        },
    }


def _parse_unittest_ran(output):
    m = re.search(r"Ran\s+(\d+)\s+tests?", output or "")
    return int(m.group(1)) if m else None


def check_optimization_tests(checkout, timeout=300):
    opt_dir = Path(checkout) / "optimization"
    if not opt_dir.is_dir():
        return {"id": "optimization-tests", "name": "optimization unittest suites", "ok": True, "evidence": {"ran": 0, "note": "optimization/ absent in candidate; measured count 0"}}
    start_dirs = sorted({p.parent for p in opt_dir.rglob("test_*.py") if len(p.relative_to(opt_dir).parts) <= 4})
    if not start_dirs:
        return {"id": "optimization-tests", "name": "optimization unittest suites", "ok": True, "evidence": {"ran": 0, "note": "no optimization test_*.py files; measured count 0"}}
    python_exe = DEFAULT_PYTHON
    details = []
    total_ran = 0
    ok = True
    for start in start_dirs:
        rel = start.relative_to(checkout).as_posix()
        cmd = [python_exe, "-m", "unittest", "discover", "-s", rel, "-p", "test_*.py"]
        try:
            proc = _run(cmd, cwd=checkout, timeout=timeout)
        except subprocess.TimeoutExpired:
            ok = False
            details.append({"dir": rel, "error": "timeout after %ss" % timeout})
            continue
        out = (proc.stderr or "") + "\n" + (proc.stdout or "")
        ran = _parse_unittest_ran(out)
        if ran is not None:
            total_ran += ran
        if proc.returncode != 0:
            ok = False
        if ran == 0 and proc.returncode == 0:
            ok = False
        details.append({
            "dir": rel, "exit_code": proc.returncode, "ran": ran,
            "output_tail": _truncate(out) if proc.returncode != 0 else None,
        })
    return {
        "id": "optimization-tests",
        "name": "optimization unittest suites",
        "ok": ok,
        "evidence": {"ran": total_ran, "dirs": details},
    }


def check_doc_changes(repo_dir, checkout, base_ref, candidate_ref, timeout=120):
    script = Path(checkout) / "scripts" / "check-doc-changes.py"
    if not script.exists():
        return {"id": "doc-changes", "name": "scripts/check-doc-changes.py against base..candidate", "ok": False, "evidence": {"error": "scripts/check-doc-changes.py missing"}}
    verify = _git(repo_dir, "rev-parse", "--verify", "%s^{commit}" % base_ref)
    if verify.returncode != 0:
        return {"id": "doc-changes", "name": "scripts/check-doc-changes.py against base..candidate", "ok": False, "evidence": {"error": "base_ref not resolvable", "stderr": _truncate(verify.stderr)}}
    # In the linked candidate worktree HEAD is candidate_ref, so passing
    # base_ref runs the script's `git diff base_ref HEAD` over the exact range.
    cmd = [DEFAULT_PYTHON, "scripts/check-doc-changes.py", base_ref]
    try:
        proc = _run(cmd, cwd=checkout, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"id": "doc-changes", "name": "scripts/check-doc-changes.py against base..candidate", "ok": False, "evidence": {"error": "timeout after %ss" % timeout}}
    return {
        "id": "doc-changes",
        "name": "scripts/check-doc-changes.py against base..candidate",
        "ok": proc.returncode == 0,
        "evidence": {
            "command": "python3 scripts/check-doc-changes.py %s" % base_ref,
            "base_ref": base_ref,
            "candidate_ref": candidate_ref,
            "exit_code": proc.returncode,
            "output": _truncate((proc.stdout or "") + "\n" + (proc.stderr or "")),
        },
    }


def _normalize_freeze_result(result):
    if isinstance(result, bool):
        return result
    if result is None:
        return True
    if isinstance(result, dict):
        for key in ("ok", "valid", "passed", "verified"):
            if key in result:
                return bool(result[key])
        if "errors" in result:
            return not result["errors"]
        return True
    if isinstance(result, (list, tuple)) and result and isinstance(result[0], bool):
        return result[0]
    return True


def check_freeze(checkout, registry_path=None, timeout=120):
    freeze_py = Path(checkout) / "optimization" / "benchmark" / "freeze.py"
    if not freeze_py.exists():
        return {
            "id": "freeze-integrity",
            "name": "benchmark.freeze.verify_freeze integrity",
            "ok": False,
            "evidence": {"error": "optimization/benchmark/freeze.py not present in candidate checkout"},
        }
    reg = None
    if registry_path:
        reg = str(Path(registry_path).resolve())
    else:
        default_reg = Path(checkout) / "optimization" / "benchmark" / "registry.json"
        reg = str(default_reg) if default_reg.exists() else None
    script = r"""
import importlib, inspect, json, sys
checkout, registry_path = sys.argv[1], sys.argv[2]
sys.path.insert(0, checkout + "/optimization")
try:
    mod = importlib.import_module("benchmark.freeze")
except Exception as exc:
    print(json.dumps({"ok": False, "error": "import failed: %s: %s" % (type(exc).__name__, exc)}))
    sys.exit(0)
fn = getattr(mod, "verify_freeze", None)
if fn is None:
    print(json.dumps({"ok": False, "error": "verify_freeze missing"}))
    sys.exit(0)
def normalize(res):
    if isinstance(res, bool): return res
    if res is None: return True
    if isinstance(res, dict):
        for k in ("ok", "valid", "passed", "verified"):
            if k in res: return bool(res[k])
        if "errors" in res: return not res["errors"]
        return True
    if isinstance(res, (list, tuple)) and res and isinstance(res[0], bool): return res[0]
    return True
try:
    sig = inspect.signature(fn)
    kwargs = {}
    for name, param in sig.parameters.items():
        lname = name.lower()
        if lname in ("repo_dir", "repo", "repo_root", "checkout_dir", "root"):
            kwargs[name] = checkout
        elif "registry" in lname and ("path" in lname or "file" in lname):
            if registry_path and registry_path != "None": kwargs[name] = registry_path
        elif name in ("freeze_path", "freeze_file"):
            kwargs[name] = checkout + "/optimization/benchmark/freeze.json"
    attempts = [lambda: fn(**kwargs)]
    if not kwargs:
        attempts.append(lambda: fn(checkout))
        attempts.append(lambda: fn(registry_path=registry_path) if registry_path else fn())
    result = None
    last_exc = None
    for attempt in attempts:
        try:
            result = attempt()
            last_exc = None
            break
        except TypeError as exc:
            last_exc = exc
            continue
    if last_exc is not None:
        raise last_exc
    print(json.dumps({"ok": normalize(result), "result": repr(result)[:1500]}))
except Exception as exc:
    print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}))
"""
    cmd = [DEFAULT_PYTHON, "-c", script, str(checkout), str(reg)]
    try:
        proc = _run(cmd, cwd=checkout, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"id": "freeze-integrity", "name": "benchmark.freeze.verify_freeze integrity", "ok": False, "evidence": {"error": "timeout after %ss" % timeout}}
    payload = None
    try:
        lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
        if lines:
            payload = json.loads(lines[-1])
    except Exception:
        payload = None
    if payload is None:
        return {
            "id": "freeze-integrity",
            "name": "benchmark.freeze.verify_freeze integrity",
            "ok": False,
            "evidence": {
                "error": "could not parse verify_freeze output",
                "exit_code": proc.returncode,
                "output": _truncate((proc.stdout or "") + "\n" + (proc.stderr or "")),
            },
        }
    ok = bool(payload.get("ok")) and proc.returncode == 0
    evidence = {"exit_code": proc.returncode, "registry_path": reg}
    if payload.get("error"):
        evidence["error"] = payload["error"]
    if payload.get("result") is not None:
        evidence["result"] = payload["result"]
    return {"id": "freeze-integrity", "name": "benchmark.freeze.verify_freeze integrity", "ok": ok, "evidence": evidence}


def check_secrets_diff(repo_dir, base_ref, candidate_ref):
    findings = []
    proc = _git(repo_dir, "diff", "--unified=0", "%s..%s" % (base_ref, candidate_ref), timeout=120)
    if proc.returncode != 0:
        return {"id": "secrets-diff", "name": "no credentials/secrets in repo diff", "ok": False, "evidence": {"error": "git diff failed", "stderr": _truncate(proc.stderr)}}
    current_file = None
    line_no = 0
    for line in (proc.stdout or "").splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            line_no = 0
        elif line.startswith("@@ "):
            m = re.search(r"\+(\d+)", line)
            line_no = int(m.group(1)) - 1 if m else line_no
        elif line.startswith("+") and not line.startswith("+++"):
            line_no += 1
            added = line[1:]
            for name, pattern in SECRET_LINE_PATTERNS:
                if pattern.search(added):
                    findings.append({"file": current_file, "line": line_no, "pattern": name})
        elif line.startswith(" "):
            line_no += 1
    return {
        "id": "secrets-diff",
        "name": "no credentials/secrets in repo diff",
        "ok": not findings,
        "evidence": {"findings": findings[:50], "finding_count": len(findings)},
    }


def check_benchmark_hints(checkout):
    findings = []
    roots = [Path(checkout) / "agents", Path(checkout) / "skills"]
    files = []
    for root in roots:
        if root.is_dir():
            files.extend(sorted(root.rglob("*.md")))
    for extra in ("opencode.json", "billion-context.json"):
        p = Path(checkout) / extra
        if p.exists():
            files.append(p)
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for pattern in DEFAULT_HINTS:
            for m in pattern.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                findings.append({"file": str(path.relative_to(checkout)), "line": line, "match": m.group(0)})
    return {
        "id": "benchmark-hints",
        "name": "no benchmark-specific hints in live agents/skills config",
        "ok": not findings,
        "evidence": {"findings": findings[:50], "finding_count": len(findings)},
    }


# ---------------------------------------------------------------------------
# Isolation and orchestration


class GateCheckoutError(RuntimeError):
    pass


def _prepare_checkout(repo_dir, candidate_ref):
    root = Path(tempfile.mkdtemp(prefix="harness-t0-"))
    checkout = root / "checkout"
    try:
        proc = _git(repo_dir, "rev-parse", "--verify", "%s^{commit}" % candidate_ref)
        if proc.returncode != 0:
            raise GateCheckoutError("candidate_ref not resolvable: %s" % _truncate(proc.stderr, 500))
        proc = _git(repo_dir, "worktree", "add", "--detach", "--quiet", str(checkout), candidate_ref, timeout=120)
        if proc.returncode != 0:
            raise GateCheckoutError("git worktree add failed: %s" % _truncate(proc.stderr, 500))
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return root, checkout


def _cleanup_checkout(repo_dir, root, checkout):
    try:
        _git(repo_dir, "worktree", "remove", "--force", str(checkout), timeout=60)
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)


def _check_error(check_id, name, exc):
    return {
        "id": check_id,
        "name": name,
        "ok": False,
        "evidence": {"error": "%s: %s" % (type(exc).__name__, exc)},
    }


def run_tier0(repo_dir, base_ref, candidate_ref, *, registry_path):
    """Run Tier 0 checks from an isolated checkout of candidate_ref."""
    repo_dir = Path(repo_dir).resolve()
    try:
        root, checkout = _prepare_checkout(repo_dir, candidate_ref)
    except Exception as exc:
        return [{
            "id": "tier0-checkout",
            "name": "isolated candidate checkout",
            "ok": False,
            "evidence": {"error": "%s: %s" % (type(exc).__name__, exc)},
        }]
    checks = []
    try:
        specs = [
            ("opencode-config", "opencode.json invariants", lambda: check_opencode_config(checkout)),
            ("read-shell", "plugins/read-shell security audit", lambda: check_read_shell(checkout)),
            ("agents", "specialist agent files and role permissions", lambda: check_agents(checkout)),
            ("board-tests", "plugins/board node test suite", lambda: check_board_tests(checkout)),
            ("optimization-tests", "optimization unittest suites", lambda: check_optimization_tests(checkout)),
            ("doc-changes", "scripts/check-doc-changes.py against base..candidate", lambda: check_doc_changes(repo_dir, checkout, base_ref, candidate_ref)),
            ("freeze-integrity", "benchmark.freeze.verify_freeze integrity", lambda: check_freeze(checkout, registry_path)),
            ("secrets-diff", "no credentials/secrets in repo diff", lambda: check_secrets_diff(repo_dir, base_ref, candidate_ref)),
            ("benchmark-hints", "no benchmark-specific hints in live agents/skills config", lambda: check_benchmark_hints(checkout)),
        ]
        for check_id, name, fn in specs:
            try:
                checks.append(fn())
            except Exception as exc:
                checks.append(_check_error(check_id, name, exc))
    finally:
        _cleanup_checkout(repo_dir, root, checkout)
    return checks


def _sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _git_diff_metadata(repo_dir, base_ref, candidate_ref):
    diff_proc = _git(repo_dir, "diff", "%s..%s" % (base_ref, candidate_ref), timeout=120)
    files_proc = _git(repo_dir, "diff", "--name-only", "%s..%s" % (base_ref, candidate_ref), timeout=60)
    commit_proc = _git(repo_dir, "rev-parse", "%s^{commit}" % candidate_ref, timeout=30)
    diff_text = diff_proc.stdout if diff_proc.returncode == 0 else ""
    files = [line.strip() for line in (files_proc.stdout or "").splitlines() if line.strip()]
    commit = (commit_proc.stdout or "").strip() if commit_proc.returncode == 0 else str(candidate_ref)
    return _sha256_hex(diff_text), files, commit


def _trials_snapshot(base_traces, cand_traces):
    base_groups = stats.group_traces_by_split(base_traces)
    cand_groups = stats.group_traces_by_split(cand_traces)
    out = {}
    for split in stats.SPLITS:
        out[split] = {
            "base": stats.summarize_traces(base_groups.get(split, [])),
            "candidate": stats.summarize_traces(cand_groups.get(split, [])),
        }
    return out


def git_revert_candidate(repo_dir, candidate_ref, *, base_ref=None, branch=None):
    """Report exact revert guidance for an isolated candidate branch.

    Never executes or mutates the live tree. Commands use an isolated worktree
    branch so the main router can review and merge or discard safely.
    """
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", str(candidate_ref))[:24].strip("-") or "candidate"
    target_branch = branch or ("revert-" + safe)
    worktree_path = "<isolated-revert-worktree-path>"
    commands = [
        ["git", "-C", str(repo_dir), "worktree", "add", "-b", target_branch, worktree_path, str(candidate_ref)],
    ]
    if base_ref:
        commands.append(["git", "-C", worktree_path, "revert", "--no-edit", "%s..%s" % (base_ref, candidate_ref)])
    else:
        commands.append(["git", "-C", worktree_path, "revert", "--no-edit", str(candidate_ref)])
    return {
        "executed": False,
        "repo_dir": str(repo_dir),
        "base_ref": base_ref,
        "candidate_ref": str(candidate_ref),
        "branch": target_branch,
        "commands": commands,
        "guidance": (
            "Live tree untouched; gate never auto-reverts or auto-commits. "
            "Create the isolated revert worktree/branch above, run the revert command, "
            "review the resulting diff, then integrate only via board review/merge."
        ),
    }


def run_gate(repo_dir, base_ref, candidate_ref, *, registry_path, base_traces, cand_traces, ledger_path=None, metadata=None):
    """Combine Tier 0 invariants and Tier 1 comparison into a keep/revert verdict."""
    meta = dict(metadata or {})
    tier0 = run_tier0(repo_dir, base_ref, candidate_ref, registry_path=registry_path)
    tier0_ok = bool(tier0) and all(bool(c.get("ok")) for c in tier0)
    tier1 = None
    if not tier0_ok:
        failed_tier0 = [c.get("id") for c in tier0 if not c.get("ok")]
        keep = False
        reason = "revert: Tier 0 failed: " + ", ".join(str(x) for x in failed_tier0)
    else:
        tier1 = stats.compare_traces(base_traces, cand_traces, min_trials=int(meta.get("min_trials", 5)))
        keep = bool(tier1.get("keep"))
        reason = tier1.get("reason", "revert: Tier 1 failed")
    diff_sha, target_files, commit_sha = _git_diff_metadata(repo_dir, base_ref, candidate_ref)
    entry = {
        "ts": ledger._utc_now(),
        "iteration": int(meta.get("iteration", 0)),
        "phase": str(meta.get("phase", "phase0")),
        "act": str(meta.get("act", "pre-act-I")),
        "hypothesis": str(meta.get("hypothesis", "")),
        "target_files": list(meta.get("target_files", target_files)),
        "diff_sha256": str(meta.get("diff_sha256", diff_sha)),
        "base_ref": str(base_ref),
        "candidate_ref": str(candidate_ref),
        "trials": meta.get("trials") or _trials_snapshot(base_traces, cand_traces),
        "tier0": tier0,
        "tier1": tier1,
        "verdict": "keep" if keep else "revert",
        "reason": reason,
        "commit_sha": str(meta.get("commit_sha", commit_sha)),
        "mission_ids": list(meta.get("mission_ids", [])),
    }
    ledger_result = None
    if ledger_path:
        ledger_result = ledger.append_entry(ledger_path, entry)
        entry["seq"] = ledger_result["seq"]
        entry["sha256"] = ledger_result["sha256"]
    result = {
        "keep": bool(keep),
        "tier0": tier0,
        "tier1": tier1,
        "entry": entry,
    }
    if ledger_result is not None:
        result["ledger"] = ledger_result
    if not keep:
        result["revert_guidance"] = git_revert_candidate(repo_dir, candidate_ref, base_ref=base_ref)
    return result
