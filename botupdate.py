"""Sales-bot updater used by the Monitoring page.

The bot is a *separate* application (usually a git checkout run by systemd).
Nothing here takes a command or path from an HTTP request:

* directory / service name come from ``.env`` (BOT_DIR, BOT_SERVICE) or from the
  owner-only settings form, and are validated strictly;
* an optional ``BOT_UPDATE_CMD`` (``.env`` only) replaces the default procedure;
* every external process is started with an argument list (never ``shell=True``)
  except ``BOT_UPDATE_CMD`` which the server administrator wrote themselves.

Default procedure: git fetch → fast-forward pull → pip install -r requirements.txt
→ systemctl restart → health check → automatic rollback if the service does not
come back up.
"""
import os
import re
import shlex
import subprocess
import threading
import time
import uuid
import zipfile
import tempfile
import shutil

SERVICE_RE = re.compile(r"^[A-Za-z0-9_.@-]{1,64}$")
MAX_LINES = 600
_LOCK = threading.Lock()
_JOB = {}          # the most recent job (only one may run at a time)


# ---------------------------------------------------------------- validation
def valid_service(name):
    name = (name or "").strip()
    if name.endswith(".service"):
        name = name[:-8]
    return name if SERVICE_RE.match(name) else None


def valid_dir(path, forbidden=()):
    """Absolute, existing directory that is not (inside) the panel's own directory."""
    path = (path or "").strip()
    if not path or "\x00" in path or not os.path.isabs(path):
        return None
    real = os.path.realpath(path)
    if not os.path.isdir(real) or real == "/":
        return None
    for bad in forbidden:
        bad = os.path.realpath(bad)
        if real == bad or real.startswith(bad + os.sep):
            return None
    return real


# ------------------------------------------------------------------ process
def _env():
    env = dict(os.environ)
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="true", LC_ALL="C.UTF-8",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUNBUFFERED="1")
    return env


def run(args, cwd=None, timeout=120, shell_cmd=None):
    """Return (returncode, combined_output). Never raises."""
    try:
        if shell_cmd is not None:
            p = subprocess.run(["bash", "-lc", shell_cmd], cwd=cwd, env=_env(), timeout=timeout,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        else:
            p = subprocess.run(args, cwd=cwd, env=_env(), timeout=timeout,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else ""
        return 124, (out + "\n[timeout after %ss]" % timeout).strip()
    except FileNotFoundError as e:
        return 127, "command not found: %s" % e.filename
    except OSError as e:
        return 126, str(e)


def git(d, *a, timeout=60):
    return run(["git", "-c", "safe.directory=" + d, *a], cwd=d, timeout=timeout)


def _since_ts(mono):
    """Epoch seconds when the unit became active (systemd monotonic µs since boot → wall clock)."""
    try:
        mono = int(mono)
        if mono <= 0:
            return None
        up = float(open("/proc/uptime", encoding="ascii").read().split()[0])
        return int(time.time() - (up - mono / 1e6))
    except (OSError, ValueError, TypeError, IndexError):
        return None


def service_state(name):
    """ActiveState / SubState / since for a systemd unit, or {'exists': False}."""
    name = valid_service(name)
    if not name:
        return {"name": name or "", "exists": False}
    rc, out = run(["systemctl", "show", name + ".service", "--no-pager",
                   "-p", "LoadState", "-p", "ActiveState", "-p", "SubState", "-p", "MainPID",
                   "-p", "ActiveEnterTimestampMonotonic", "-p", "NRestarts", "-p", "MemoryCurrent"], timeout=6)
    info = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k] = v
    if rc != 0 or info.get("LoadState") in (None, "not-found"):
        return {"name": name, "exists": False}
    mem = info.get("MemoryCurrent", "")
    return {"name": name, "exists": True, "active": info.get("ActiveState") == "active",
            "state": info.get("ActiveState"), "substate": info.get("SubState"),
            "pid": int(info["MainPID"]) if info.get("MainPID", "0").isdigit() and info["MainPID"] != "0" else None,
            "since_ts": _since_ts(info.get("ActiveEnterTimestampMonotonic")),
            "restarts": int(info["NRestarts"]) if info.get("NRestarts", "").isdigit() else None,
            "memory": int(mem) if mem.isdigit() else None}


# ------------------------------------------------------------------- status
def repo_info(d, fetch=False):
    """Git facts about the bot checkout. `fetch=True` contacts the remote (slow)."""
    out = {"is_git": os.path.isdir(os.path.join(d, ".git"))}
    if not out["is_git"]:
        return out
    rc, v = git(d, "rev-parse", "--short=8", "HEAD")
    out["commit"] = v if rc == 0 else None
    rc, v = git(d, "log", "-1", "--format=%s|%an|%ct")
    if rc == 0 and v.count("|") >= 2:
        s, a, t = v.rsplit("|", 2)
        out.update(subject=s[:200], author=a[:80], committed_at=int(t) if t.isdigit() else None)
    rc, v = git(d, "rev-parse", "--abbrev-ref", "HEAD")
    out["branch"] = v if rc == 0 else None
    rc, v = git(d, "status", "--porcelain", "--untracked-files=no")
    out["dirty"] = bool(v.strip()) if rc == 0 else None
    rc, v = git(d, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    out["upstream"] = v if rc == 0 else None
    if fetch and out["upstream"]:
        rc, v = git(d, "fetch", "--prune", timeout=40)
        out["fetch_ok"] = rc == 0
        if rc != 0:
            out["fetch_error"] = v[-300:]
    if out["upstream"]:
        rc, v = git(d, "rev-list", "--count", "HEAD..@{u}")
        out["behind"] = int(v) if rc == 0 and v.isdigit() else None
        rc, v = git(d, "rev-list", "--count", "@{u}..HEAD")
        out["ahead"] = int(v) if rc == 0 and v.isdigit() else None
        if out.get("behind"):
            rc, v = git(d, "log", "--format=%h|%s|%ct", "-n", "8", "HEAD..@{u}")
            items = []
            for line in (v.splitlines() if rc == 0 else []):
                p = line.split("|", 2)
                if len(p) == 3:
                    items.append({"hash": p[0], "subject": p[1][:160], "at": int(p[2]) if p[2].isdigit() else None})
            out["incoming"] = items
    return out


# ---------------------------------------------------------------------- job
def current_job(since=0):
    with _LOCK:
        j = dict(_JOB)
        lines = list(j.pop("lines", []))
    if not j:
        return None
    j["lines"] = lines[since:]
    j["next"] = len(lines)
    return j


def is_running():
    with _LOCK:
        return _JOB.get("state") == "running"


def _log(job, text):
    with _LOCK:
        for ln in str(text).splitlines() or [""]:
            job["lines"].append({"t": int(time.time()), "m": ln[:400]})
        if len(job["lines"]) > MAX_LINES:
            del job["lines"][: len(job["lines"]) - MAX_LINES]


def _step(job, n, title):
    with _LOCK:
        job["step"] = n
        job["step_title"] = title
    _log(job, "▸ [%d/%d] %s" % (n, job["steps"], title))


def start(cfg, on_finish=None):
    """cfg: dict(dir, service, cmd, venv). Returns (job_dict | None, error | None)."""
    with _LOCK:
        if _JOB.get("state") == "running":
            return None, "running"
        _JOB.clear()
        _JOB.update(id=uuid.uuid4().hex[:12], state="running", started=int(time.time()), finished=None,
                    ok=None, step=0, step_title="", steps=5, lines=[], from_commit=None, to_commit=None,
                    rolled_back=False)
        job = _JOB
    threading.Thread(target=_work, args=(job, cfg, on_finish), daemon=True, name="bot-update").start()
    return current_job(), None


def _finish(job, ok, on_finish):
    with _LOCK:
        job.update(state="ok" if ok else "failed", ok=ok, finished=int(time.time()))
    _log(job, "✔ Update finished successfully." if ok else "✖ Update failed.")
    if on_finish:
        try:
            on_finish(current_job())
        except Exception:
            pass


def _find_pip(d, venv):
    for cand in ([venv] if venv else []) + [os.path.join(d, ".venv"), os.path.join(d, "venv"), os.path.join(d, "env")]:
        p = os.path.join(cand, "bin", "pip")
        if os.path.isfile(p):
            return p
    return None


def _safe_zip_update(job, cfg):
    """Install the newest supplied AMPanel ZIP into the live app directory.

    Runtime state (.env, databases, backups, uploads, virtualenvs and logs) is
    deliberately preserved. Files are staged and the old code files are backed
    up so a failed extraction can be rolled back before restarting the service.
    """
    target = os.path.realpath(cfg["target_dir"])
    archive = os.path.realpath(cfg["zip_path"])
    if not os.path.isfile(archive) or not archive.startswith(os.path.realpath(cfg.get("zip_root", "/root")) + os.sep):
        raise RuntimeError("Update ZIP is missing or outside /root")
    excluded = {".env", ".env.example", "ampanel.db", "database.db"}
    excluded_dirs = {".git", ".venv", "venv", "env", "__pycache__", "backups", "backup", "logs", "uploads", "private_receipts"}
    with zipfile.ZipFile(archive) as zf:
        members = []
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            parts = [x for x in name.split("/") if x not in ("", ".")]
            if not parts or name.startswith("/") or ".." in parts:
                continue
            # Uploaded project ZIPs contain a single top-level project folder.
            rel = parts[1:] if len(parts) > 1 and parts[0].lower().startswith("ampanel") else parts
            leaf = rel[-1].lower() if rel else ""
            if (not rel or any(x in excluded_dirs for x in rel) or leaf in excluded or
                    leaf.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm"))):
                continue
            if info.is_dir():
                continue
            members.append((info, rel))
        if not members:
            raise RuntimeError("ZIP contains no installable AMPanel files")
        stage = tempfile.mkdtemp(prefix="ampanel-update-")
        backup = tempfile.mkdtemp(prefix="ampanel-backup-")
        changed = []
        try:
            for info, rel in members:
                out = os.path.realpath(os.path.join(stage, *rel))
                if not out.startswith(stage + os.sep):
                    raise RuntimeError("Unsafe ZIP member")
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with zf.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            _step(job, 2, "Installing files from ZIP")
            for root, _, files in os.walk(stage):
                for fn in files:
                    src = os.path.join(root, fn)
                    rel = os.path.relpath(src, stage)
                    dst = os.path.join(target, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if os.path.exists(dst):
                        old = os.path.join(backup, rel)
                        os.makedirs(os.path.dirname(old), exist_ok=True)
                        shutil.copy2(dst, old)
                    changed.append((dst, os.path.join(backup, rel) if os.path.exists(dst) else None))
                    shutil.copy2(src, dst)
            with _LOCK:
                job["zip_files"] = len(changed)
            _log(job, "Installed %d files from %s" % (len(changed), os.path.basename(archive)))
            return changed, backup
        except Exception:
            for dst, old in reversed(changed):
                try:
                    if old and os.path.exists(old): shutil.copy2(old, dst)
                    elif os.path.exists(dst): os.remove(dst)
                except OSError: pass
            shutil.rmtree(backup, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def _work(job, cfg, on_finish):
    d, svc, cmd = cfg["dir"], cfg.get("service"), cfg.get("cmd")
    ok = False
    try:
        if cfg.get("zip_mode"):
            _step(job, 1, "Validating AMPanel update ZIP")
            changed, backup = _safe_zip_update(job, cfg)
            try:
                _step(job, 3, "Installing Python dependencies")
                req = os.path.join(d, "requirements.txt")
                pip = _find_pip(d, cfg.get("venv"))
                if os.path.isfile(req) and pip:
                    rc, out = run([pip, "install", "-q", "-r", req], cwd=d, timeout=600)
                    _log(job, out[-1800:] if out else "Dependencies OK")
                    if rc != 0: raise RuntimeError("Dependency installation failed")
                _step(job, 4, "Restarting AMPanel service")
                if svc:
                    rc, out = run(["systemctl", "restart", svc + ".service"], timeout=60)
                    if out: _log(job, out[-1000:])
                    if rc != 0: raise RuntimeError("Could not restart panel service")
                    _step(job, 5, "Checking panel service health")
                    healthy = False
                    for _ in range(10):
                        time.sleep(1.5)
                        st = service_state(svc)
                        if st.get("active") and st.get("substate") == "running":
                            healthy = True; break
                    if not healthy: raise RuntimeError("Panel service did not become healthy")
                _log(job, "AMPanel ZIP update completed successfully.")
                return _finish(job, True, on_finish)
            except Exception:
                _log(job, "Update failed; restoring previous application files.")
                for dst, old_path in reversed(changed):
                    try:
                        if old_path and os.path.exists(old_path): shutil.copy2(old_path, dst)
                        elif os.path.exists(dst): os.remove(dst)
                    except OSError as restore_error: _log(job, "Rollback warning: " + str(restore_error)[:180])
                if svc:
                    run(["systemctl", "restart", svc + ".service"], timeout=60)
                raise
            finally:
                shutil.rmtree(backup, ignore_errors=True)
        old = None
        is_git = os.path.isdir(os.path.join(d, ".git"))
        if is_git:
            rc, old = git(d, "rev-parse", "HEAD")
            old = old if rc == 0 else None
            with _LOCK:
                job["from_commit"] = (old or "")[:8] or None

        if cmd:
            job["steps"] = 3
            _step(job, 1, "Running custom BOT_UPDATE_CMD")
            rc, out = run(None, cwd=d, timeout=900, shell_cmd=cmd)
            _log(job, out[-4000:] if out else "(no output)")
            if rc != 0:
                _log(job, "Command exited with code %s" % rc)
                return _finish(job, False, on_finish)
        else:
            if not is_git:
                _log(job, "The bot directory is not a git repository. Set BOT_UPDATE_CMD in .env or clone the bot with git.")
                return _finish(job, False, on_finish)

            _step(job, 1, "Checking working tree")
            rc, v = git(d, "status", "--porcelain", "--untracked-files=no")
            if v.strip():
                _log(job, "Local modifications found — refusing to overwrite them:\n" + v[:800])
                return _finish(job, False, on_finish)
            rc, up = git(d, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
            if rc != 0:
                _log(job, "Current branch has no upstream. Run: git branch --set-upstream-to=origin/<branch>")
                return _finish(job, False, on_finish)
            _log(job, "Upstream: " + up)

            _step(job, 2, "Fetching latest code")
            rc, v = git(d, "fetch", "--prune", timeout=90)
            _log(job, v[-1500:] if v else "fetch ok")
            if rc != 0:
                return _finish(job, False, on_finish)
            rc, behind = git(d, "rev-list", "--count", "HEAD..@{u}")
            if rc == 0 and behind == "0":
                _log(job, "Already up to date — nothing to pull.")
            rc, v = git(d, "pull", "--ff-only", timeout=120)
            _log(job, v[-1500:])
            if rc != 0:
                return _finish(job, False, on_finish)

            _step(job, 3, "Installing dependencies")
            req = os.path.join(d, "requirements.txt")
            pip = _find_pip(d, cfg.get("venv"))
            if os.path.isfile(req) and pip:
                rc, v = run([pip, "install", "-q", "-r", req], cwd=d, timeout=600)
                _log(job, v[-1500:] if v else "dependencies ok")
                if rc != 0:
                    _rollback(job, d, svc, old)
                    return _finish(job, False, on_finish)
            else:
                _log(job, "No requirements.txt / virtualenv found — skipped.")

        if is_git:
            rc, new = git(d, "rev-parse", "HEAD")
            with _LOCK:
                job["to_commit"] = new[:8] if rc == 0 else None

        n = job["steps"]
        if svc:
            _step(job, n - 1, "Restarting service " + svc)
            rc, v = run(["systemctl", "restart", svc + ".service"], timeout=60)
            if v:
                _log(job, v[-800:])
            if rc != 0:
                _rollback(job, d, svc, old)
                return _finish(job, False, on_finish)
            _step(job, n, "Health check")
            healthy = False
            for _ in range(8):
                time.sleep(1.5)
                st = service_state(svc)
                if st.get("active") and st.get("substate") == "running":
                    healthy = True
                    # must stay up for a few more seconds (catches crash loops)
                    time.sleep(3)
                    st = service_state(svc)
                    healthy = bool(st.get("active") and st.get("substate") == "running")
                    break
            if not healthy:
                rc, v = run(["journalctl", "-u", svc + ".service", "-n", "25", "--no-pager"], timeout=10)
                _log(job, v[-2500:])
                _log(job, "Service did not stay up after the update.")
                _rollback(job, d, svc, old)
                return _finish(job, False, on_finish)
            _log(job, "Service %s is running." % svc)
        else:
            _step(job, n - 1, "Restart")
            _log(job, "BOT_SERVICE is not configured — code updated but nothing was restarted.")
            _step(job, n, "Done")
        ok = True
        _finish(job, True, on_finish)
    except Exception as e:  # never leave a job stuck in "running"
        _log(job, "Unexpected error: %s" % type(e).__name__)
        if not job.get("finished"):
            _finish(job, False, on_finish)


def _rollback(job, d, svc, old):
    if not old or not os.path.isdir(os.path.join(d, ".git")):
        return
    rc, cur = git(d, "rev-parse", "HEAD")
    if rc != 0 or cur == old:
        return
    _log(job, "Rolling back to %s …" % old[:8])
    rc, v = git(d, "reset", "--hard", old)
    _log(job, v[-300:])
    if rc == 0:
        with _LOCK:
            job["rolled_back"] = True
            job["to_commit"] = old[:8]
        if svc:
            run(["systemctl", "restart", svc + ".service"], timeout=60)
            _log(job, "Previous version restored and service restarted.")
