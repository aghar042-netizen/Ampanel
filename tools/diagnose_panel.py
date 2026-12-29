#!/usr/bin/env python3
"""Time every 3x-ui call AMPanel makes, so you can see which one is slow.

    python3 tools/diagnose_panel.py --url https://host:2053/BASEPATH --user admin --password '...'
    python3 tools/diagnose_panel.py --url ... --token APITOKEN --client SOME_EMAIL

--client EMAIL also sends a harmless no-op update (the client's own current values) and times it.
Run it FROM THE AMPANEL SERVER, with AMPanel idle, then again while the dashboard is open.
"""
import argparse, json, sys, time
from urllib.parse import quote
import requests

ap = argparse.ArgumentParser()
ap.add_argument("--url", required=True)
ap.add_argument("--user"); ap.add_argument("--password"); ap.add_argument("--token")
ap.add_argument("--client", help="email of an existing client for the update test")
ap.add_argument("--insecure", action="store_true")
a = ap.parse_args()
base = a.url.rstrip("/")
s = requests.Session(); s.verify = not a.insecure


def t(label, fn):
    t0 = time.time()
    try:
        r = fn()
        ms = (time.time() - t0) * 1000
        size = len(r.content) / 1024
        print(f"{label:34s} {ms:9.0f} ms  HTTP {r.status_code}  {size:9.1f} KB")
        return r
    except Exception as e:
        print(f"{label:34s} {(time.time() - t0) * 1000:9.0f} ms  FAILED: {type(e).__name__}: {str(e)[:90]}")
        return None


H = {"Connection": "close"}
if a.token:
    s.headers["Authorization"] = "Bearer " + a.token
else:
    t("login", lambda: s.post(base + "/login", data={"username": a.user, "password": a.password}, timeout=60, headers=H))
t("server/status", lambda: s.get(base + "/panel/api/server/status", timeout=60, headers=H))
r = t("inbounds/list (whole panel)", lambda: s.get(base + "/panel/api/inbounds/list", timeout=120, headers=H))
if r is not None:
    try:
        obj = r.json().get("obj") or []
        n = sum(len(json.loads(i.get("settings") or "{}").get("clients", [])) for i in obj)
        print(f"   -> {len(obj)} inbounds, {n} client records inside them")
    except Exception:
        pass
t("clients/list (whole panel)", lambda: s.get(base + "/panel/api/clients/list", timeout=120, headers=H))
t("onlines", lambda: s.post(base + "/panel/api/inbounds/onlines", timeout=60, headers=H))
if a.client:
    q = quote(a.client, safe="")
    g = t("clients/get/<email> (one client)", lambda: s.get(base + "/panel/api/clients/get/" + q, timeout=60, headers=H))
    try:
        o = g.json()["obj"]; c = o.get("client", o)
        body = {k: c[k] for k in ("email", "enable", "totalGB", "expiryTime", "limitIp", "tgId", "subId", "comment", "flow", "security", "reset") if k in c}
        body["id"] = str(c.get("uuid") or c.get("id"))
    except Exception as e:
        sys.exit(f"cannot read client: {e}")
    t("clients/update (no-op) #1", lambda: s.post(base + "/panel/api/clients/update/" + q, json=body, timeout=120, headers=H))
    t("clients/update (no-op) #2", lambda: s.post(base + "/panel/api/clients/update/" + q, json=body, timeout=120, headers=H))
    t("clients/update (no-op) #3", lambda: s.post(base + "/panel/api/clients/update/" + q, json=body, timeout=120, headers=H))
print("\nRule of thumb: if clients/update alone takes many seconds while nothing else runs, 3x-ui itself is slow\n"
      "(xray restart / huge DB / disk / CPU). If it is fast alone but slow with the dashboard open, it is load.")
