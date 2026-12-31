"""Per-panel snapshot cache + tolerant 3x-ui payload parsers.

Why this module exists
----------------------
The dashboard used to call every connected 3x-ui panel *inside* the HTTP request that
renders the client list, so a single slow panel delayed (or emptied) the whole page and
endpoint failures were converted into empty lists.  Here every panel gets its own
snapshot that is refreshed in the background:

* requests only read the last snapshot (never wait for a remote panel);
* one panel is refreshed by at most one worker at a time (no duplicate concurrent calls);
* a failed refresh keeps the previous data but marks it ``stale`` - it is never presented
  as fresh and the error is stored so the UI / owner API can show it;
* ``invalidate()`` (after a write) makes the next read schedule an immediate refresh and a
  refresh that was already running when the write happened cannot mark data as clean.

The module is independent of Flask/SQLite so it can be unit-tested directly.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

LIST_KEYS = ("items", "clients", "list", "data", "records", "rows", "inbounds", "obj")


class SyncError(Exception):
    """Raised by a fetch function when *no* data source answered. Carries the endpoint diagnostics."""

    def __init__(self, message, endpoints=None, error_type="unknown"):
        super().__init__(message)
        self.endpoints = endpoints or []
        self.error_type = error_type


# ---------------------------------------------------------------- parsing helpers
def as_list(obj, keys=LIST_KEYS):
    """Return the list hiding in an API ``obj`` (list, or dict wrapping a list one level deep)."""
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, list):
                return v
        for v in obj.values():            # one extra level: {"obj": {"data": {"items": [...]}}}
            if isinstance(v, dict):
                for k in keys:
                    if isinstance(v.get(k), list):
                        return v[k]
    return []


def to_int(v, default=0):
    try:
        if isinstance(v, bool):
            return int(v)
        return int(float(v))
    except (TypeError, ValueError):
        return default


def int_list(v):
    if v is None or v == "":
        return []
    if not isinstance(v, (list, tuple, set)):
        v = [v]
    out = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("id", x.get("inboundId"))
        n = to_int(x, None)
        if n is not None and n not in out:
            out.append(n)
    return out


def inbound_settings_clients(ib):
    import json
    s = ib.get("settings")
    if isinstance(s, str):
        try:
            s = json.loads(s or "{}")
        except ValueError:
            return []
    if not isinstance(s, dict):
        return []
    cl = s.get("clients")
    return [c for c in cl if isinstance(c, dict)] if isinstance(cl, list) else []


def _email_key(email):
    return str(email or "").strip().casefold()


def _entry(email, ib):
    return dict(email=str(email or "").strip(), total=0, expiryTime=0, enable=True, up=0, down=0,
                inbound=ib, uid="", subId="", ibs=[])


def merge_inbound_clients(inbounds):
    """Build ``{email: entry}`` from inbound ``settings.clients`` and ``clientStats``.

    The same e-mail may exist in several inbounds. 3x-ui keeps *one* traffic row per e-mail
    and repeats it in every inbound's clientStats, so usage is taken as the max (never summed).
    Returns ``(clients, info)`` where info counts rows that could not be used.
    """
    out, info = {}, dict(skipped_no_email=0, inbounds=0, duplicates=0)

    def ent(key, ib, display_email):
        entry = out.setdefault(key, _entry(display_email, ib))
        if not entry.get("email"):
            entry["email"] = display_email
        return entry

    for i in inbounds:
        if not isinstance(i, dict):
            continue
        info["inbounds"] += 1
        iid = i.get("id")
        for c in inbound_settings_clients(i):
            em = str(c.get("email") or "").strip()
            if not em:
                info["skipped_no_email"] += 1
                continue
            o = ent(_email_key(em), iid, em)
            if not o.get("email"):
                o["email"] = em
            if iid in o["ibs"]:
                info["duplicates"] += 1
            else:
                o["ibs"].append(iid)
            o.update(total=c.get("totalGB") or o["total"],
                     expiryTime=c.get("expiryTime") or o["expiryTime"],
                     enable=c.get("enable", True),
                     uid=o["uid"] or c.get("id") or c.get("password") or em,
                     subId=c.get("subId") or o["subId"])
        # clientStats may retain traffic rows after a client was deleted from
        # settings.clients. Treat settings as the authoritative existence list;
        # otherwise deleted clients remain visible forever as ghost accounts.
        configured = {_email_key(c.get("email")) for c in inbound_settings_clients(i)
                      if str(c.get("email") or "").strip()}
        for s in (i.get("clientStats") or []):
            if not isinstance(s, dict):
                continue
            em = str(s.get("email") or "").strip()
            if not em:
                info["skipped_no_email"] += 1
                continue
            if _email_key(em) not in configured:
                continue
            o = ent(_email_key(em), iid, em)
            if not o.get("email"):
                o["email"] = em
            if iid not in o["ibs"]:
                o["ibs"].append(iid)
            o.update(up=max(o["up"], to_int(s.get("up"))), down=max(o["down"], to_int(s.get("down"))),
                     enable=s.get("enable", o["enable"]),
                     expiryTime=(s.get("expiryTime") if s.get("expiryTime") not in (None, 0, "0", "") else o["expiryTime"]))
            o["total"] = o["total"] or s.get("total") or 0
    return out, info


def parse_modern_clients(obj):
    """Normalise ``/panel/api/clients/list`` (shape differs between releases/forks)."""
    items = as_list(obj)
    out, skipped = [], 0
    for it in items:
        if not isinstance(it, dict):
            skipped += 1
            continue
        em = str(it.get("email") or "").strip()
        if not em:
            skipped += 1
            continue
        tr = it.get("traffic") if isinstance(it.get("traffic"), dict) else {}
        ibs = int_list(it.get("inboundIds") if it.get("inboundIds") is not None else
                       it.get("inbound_ids", it.get("inbounds", it.get("inboundId"))))
        fields = {"up": tr.get("up", it.get("up")), "down": tr.get("down", it.get("down")),
                  "expiryTime": it.get("expiryTime", it.get("expiry")),
                  "total": it.get("totalGB", it.get("total", tr.get("total")))}
        out.append({"email": em, "email_key": _email_key(em),
                    **{k: to_int(v) for k, v in fields.items()},
                    # Presence, not truthiness, distinguishes reset/unlimited from missing fields.
                    "present": {k for k, v in fields.items() if v not in (None, "")} |
                               ({"enable"} if it.get("enable") is not None else set()),
                    "enable": it.get("enable", True),
                    "inbounds": ibs, "subId": it.get("subId") or "", "raw": it})
    return out, skipped


def combine(inbound_clients, modern_clients):
    """Overlay the modern client list on top of the inbound-derived map (union, never a loss)."""
    out = {k: dict(v, ibs=list(v["ibs"])) for k, v in inbound_clients.items()}
    for s in modern_clients:
        em = s["email"]
        key = s.get("email_key") or _email_key(em)
        ibs = s.get("inbounds") or []
        o = out.setdefault(key, _entry(em, (ibs or [0])[0]))
        if not o.get("email"):
            o["email"] = em
        for x in ibs:
            if x not in o["ibs"]:
                o["ibs"].append(x)
        present = s.get("present", set(s))
        for field in ("up", "down", "total", "expiryTime", "enable"):
            if field in present and s.get(field) is not None:
                o[field] = s[field]
        if s.get("subId"):
            o["subId"] = s["subId"]
    # Some 3x-ui forks return absolute expiry in seconds instead of milliseconds.
    # Normalize positive timestamps before AMPanel compares them with browser epoch ms.
    for client in out.values():
        exp = to_int(client.get("expiryTime"))
        if exp > 0 and exp < 100_000_000_000:
            client["expiryTime"] = exp * 1000
    return out


# ---------------------------------------------------------------- snapshot manager
def _empty(pid):
    return dict(panel_id=pid, status="pending", error=None, error_type=None, clients={}, inbound_names={}, inbound_totals={}, live_total=None, disabled_inbounds=[],
                online=None, online_error=None, endpoints=[], warnings=[], response_ms=None,
                last_sync=None, last_attempt=None, stale=False, dirty=False, refreshing=False,
                source=None)


class PanelSync:
    """Background refresher. ``fetch(pid)`` does the real network work and returns a dict with
    ``clients, inbound_names, online, online_error, endpoints, warnings, status, source``
    or raises :class:`SyncError`."""

    def __init__(self, fetch, panel_ids, ttl=20.0, workers=12, idle_stop=300.0, log=None, background=True,
                 on_update=None):
        self._fetch, self._panel_ids = fetch, panel_ids
        self.ttl, self.idle_stop, self.log, self.background = ttl, idle_stop, log, background
        self.on_update = on_update
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._snaps, self._inflight, self._gen, self._rerun = {}, set(), {}, set()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="xp-sync")
        self._thread, self._touched = None, 0.0

    # -- reading (never blocks on the network)
    def get(self, pid):
        with self._lock:
            s = self._snaps.get(pid)
            if s is None:
                return None
            d = dict(s)
            d["refreshing"] = pid in self._inflight
            return d

    def is_fresh(self, s):
        # after a failed/timed-out sync wait 3x longer: retrying a heavy download every 20s against a
        # struggling panel keeps it busy and makes users' own edits time out as well
        ttl = self.ttl * 3 if (s and s.get("status") == "error") else self.ttl
        return bool(s) and s["status"] != "pending" and not s["dirty"] and \
            s["last_attempt"] is not None and time.time() - s["last_attempt"] < ttl

    def ensure(self, pid):
        """Return the current snapshot (or None) and schedule a refresh if it is missing/old."""
        self.touch()
        s = self.get(pid)
        if not self.is_fresh(s):
            self.request_refresh(pid)
        return self.get(pid)

    # -- scheduling
    def request_refresh(self, pid, force=False):
        with self._lock:
            if pid in self._inflight:
                if force:
                    self._rerun.add(pid)
                return False
            self._inflight.add(pid)
            self._snaps.setdefault(pid, _empty(pid))
            gen = self._gen.get(pid, 0)
        self._pool.submit(self._run, pid, gen)
        return True

    def refresh_now(self, pid):
        """Synchronous refresh (tests / explicit calls). Skips if one is already running."""
        with self._lock:
            if pid in self._inflight:
                return self.get(pid)
            self._inflight.add(pid)
            self._snaps.setdefault(pid, _empty(pid))
            gen = self._gen.get(pid, 0)
        self._run(pid, gen)
        return self.get(pid)

    def refresh_force(self, pid, timeout=90.0):
        """Wait for an older in-flight fetch, then perform a new live fetch before returning."""
        deadline = time.monotonic() + max(1.0, float(timeout))
        with self._condition:
            while pid in self._inflight:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"panel {pid} sync is still running")
                self._condition.wait(min(remaining, 1.0))
            self._inflight.add(pid)
            self._snaps.setdefault(pid, _empty(pid))
            gen = self._gen.get(pid, 0)
        self._run(pid, gen)
        return self.get(pid)

    def invalidate(self, pid):
        """Data on the panel changed (we wrote to it): next read refreshes immediately."""
        with self._lock:
            self._gen[pid] = self._gen.get(pid, 0) + 1
            s = self._snaps.get(pid)
            if s is not None:
                s["dirty"] = True

    def forget(self, pid):
        with self._lock:
            self._gen[pid] = self._gen.get(pid, 0) + 1
            self._snaps.pop(pid, None)
            self._rerun.discard(pid)

    def clear(self):
        with self._lock:
            for pid in list(self._snaps):
                self.invalidate(pid)

    # -- worker
    def _run(self, pid, gen):
        t0 = time.time()
        res, err = None, None
        try:
            res = self._fetch(pid)
        except SyncError as e:
            err = e
        except Exception as e:                     # unexpected bug: record it, never swallow it
            if self.log:
                self.log.exception("panel %s sync crashed", pid)
            err = SyncError(f"{type(e).__name__}: {str(e)[:160]}", error_type="internal")
        ms = int((time.time() - t0) * 1000)
        rerun = False
        with self._lock:
            prev = self._snaps.get(pid) or _empty(pid)
            new = dict(prev)
            new.update(last_attempt=time.time(), response_ms=ms)
            if err is None:
                new.update(status=res.get("status", "connected"), error=res.get("error"), error_type=res.get("error_type"),
                           clients=res["clients"], inbound_names=res.get("inbound_names") or {}, inbound_totals=res.get("inbound_totals") or {}, live_total=res.get("live_total"),
                           disabled_inbounds=list(res.get("disabled_inbounds") or []),
                           online=res.get("online"), online_error=res.get("online_error"),
                           endpoints=res.get("endpoints") or [], warnings=res.get("warnings") or [],
                           source=res.get("source"), last_sync=time.time(), stale=False)
            else:
                new.update(status="error", error=str(err)[:300], error_type=err.error_type,
                           endpoints=err.endpoints or prev.get("endpoints", []),
                           stale=bool(prev.get("clients")))   # old data stays visible but is flagged
            new["dirty"] = self._gen.get(pid, 0) != gen       # a write happened while we were fetching
            if pid not in self._snaps:                        # panel was forgotten meanwhile
                self._inflight.discard(pid)
                return
            self._snaps[pid] = new
            self._inflight.discard(pid)
            self._condition.notify_all()
            rerun = pid in self._rerun
            self._rerun.discard(pid)
        if self.log:
            self.log.info("panel %s sync status=%s clients=%s ms=%s error=%s", pid, new["status"],
                          len(new["clients"]), ms, new["error_type"] if new["status"] == "error" else None)
        if self.on_update and new.get("status") == "connected" and not new.get("dirty"):
            try:
                self.on_update(pid, dict(new))
            except Exception:
                if self.log:
                    self.log.exception("panel %s post-sync reconciliation failed", pid)
        if rerun:
            self.request_refresh(pid)

    # -- background loop (continuous by default; idle_stop>0 opts into idle shutdown)
    def touch(self):
        self._touched = time.time()
        if not self.background:
            return
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, name="xp-sync-loop", daemon=True)
            self._thread.start()

    def _loop(self):
        while self.idle_stop <= 0 or time.time() - self._touched < self.idle_stop:
            time.sleep(min(3.0, max(1.0, self.ttl / 4)))
            try:
                for pid in self._panel_ids():
                    s = self.get(pid)
                    if not self.is_fresh(s):
                        self.request_refresh(pid)
            except Exception:
                if self.log:
                    self.log.exception("sync loop iteration failed")
