#!/usr/bin/env python3
"""Detached AMPanel ZIP updater. Runs outside the web service so restarting AMPanel
cannot kill the updater before its health check or rollback."""
import json, os, re, sys, time, shutil, zipfile, tempfile, stat, subprocess

# Files the panel cannot run without. A GitHub snapshot missing any of them is rejected.
REQUIRED_FILES=("app.py","requirements.txt","index.html","install.sh","providers/__init__.py",
                "blueprints/__init__.py","static/js/panel-app.js","static/css/panel.css")

def write_state(path, state, lines=None, **extra):
    data={"state":state,"updated":int(time.time()),"lines":lines or [],**extra}
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False)
    os.replace(tmp,path)

def main():
    if len(sys.argv)!=6: raise SystemExit("usage: worker ZIP TARGET SERVICE VENV STATUS")
    archive,target,service,venv,status=sys.argv[1:]
    archive=os.path.realpath(archive); target=os.path.realpath(target)
    lines=[]
    progress_value=0
    def log(msg, progress=None):
        nonlocal progress_value
        lines.append({"t":int(time.time()),"m":str(msg)[:400]})
        lines[:]=lines[-600:]
        if progress is not None:
            progress_value = max(progress_value, max(0, min(99, int(progress))))
        else:
            progress_value = max(progress_value, min(94, 8 + len(lines) * 10))
        write_state(status,"running",lines,step=len(lines),steps=7,progress=progress_value,zip=os.path.basename(archive))
    changed=[]; backup=tempfile.mkdtemp(prefix="ampanel-update-backup-"); stage=tempfile.mkdtemp(prefix="ampanel-update-stage-")
    try:
        if not archive.startswith("/root/") or not os.path.isfile(archive): raise RuntimeError("Update ZIP is missing or outside /root")
        log("Validating update archive", 8)
        excluded={".env",".env.example","ampanel.db","database.db"}
        excluded_dirs={".git",".venv","venv","env","__pycache__","backups","backup","logs","uploads","private_receipts"}
        members=[]
        with zipfile.ZipFile(archive) as zf:
            apps=sorted([[x for x in i.filename.replace("\\","/").split("/") if x not in ("",".")] for i in zf.infolist()
                         if i.filename.replace("\\","/").split("/")[-1]=="app.py" and not i.filename.startswith("__MACOSX/") and "tests" not in i.filename.split("/")],key=len)
            root=apps[0][:-1] if apps else []
            for info in zf.infolist():
                name=info.filename.replace("\\","/")
                parts=[x for x in name.split("/") if x not in ("",".")]
                if not parts or name.startswith("/") or ".." in parts or name.startswith("__MACOSX/"): continue
                if parts[:len(root)]!=root: continue
                rel=parts[len(root):]
                if not rel or any(x in excluded_dirs for x in rel) or rel[-1].lower() in excluded or rel[-1].lower().endswith((".db",".sqlite",".sqlite3",".db-wal",".db-shm")): continue
                if info.is_dir() or stat.S_ISLNK(info.external_attr >> 16): continue
                if info.file_size > 100*1024*1024: raise RuntimeError("An archive member is too large")
                members.append((info,rel))
            if not members: raise RuntimeError("ZIP contains no installable AMPanel files")
            # Verify essential application files are included.
            relnames={"/".join(rel) for _,rel in members}
            if not any(x=="app.py" or x.endswith("/app.py") for x in relnames): raise RuntimeError("ZIP does not contain app.py")
            # Refuse incomplete repositories before anything is copied (the panel imports these folders).
            missing=[x for x in REQUIRED_FILES if x not in relnames]
            if missing: raise RuntimeError("Repository is incomplete, update not installed. Missing: "+", ".join(missing[:5]))
            for info,rel in members:
                dst=os.path.realpath(os.path.join(stage,*rel))
                if not dst.startswith(stage+os.sep): raise RuntimeError("Unsafe ZIP member")
                os.makedirs(os.path.dirname(dst),exist_ok=True)
                with zf.open(info) as src,open(dst,"wb") as out: shutil.copyfileobj(src,out)
        log("Installing %d application files"%len(members), 24)
        for root,_,files in os.walk(stage):
            for fn in files:
                src=os.path.join(root,fn); rel=os.path.relpath(src,stage); dst=os.path.join(target,rel)
                os.makedirs(os.path.dirname(dst),exist_ok=True)
                old=None
                if os.path.exists(dst):
                    old=os.path.join(backup,rel); os.makedirs(os.path.dirname(old),exist_ok=True); shutil.copy2(dst,old)
                changed.append((dst,old))
                shutil.copy2(src,dst)
        log("Application files installed; preserving database and environment", 52)
        try:
            mgr="/usr/local/lib/ampanel/manager.sh"; newmgr=os.path.join(target,"install.sh")
            if os.path.isdir(os.path.dirname(mgr)) and os.path.isfile(newmgr):
                manager_backup = os.path.join(backup, "external-manager.sh")
                if os.path.exists(mgr):
                    shutil.copy2(mgr, manager_backup)
                    changed.append((mgr, manager_backup))
                else:
                    changed.append((mgr, None))
                shutil.copy2(newmgr,mgr+".new"); os.chmod(mgr+".new",0o755); os.replace(mgr+".new",mgr); log("Terminal menu (ampanel) refreshed", 60)
        except OSError as err: log("Menu refresh skipped: %s"%err)
        req=os.path.join(target,"requirements.txt")
        pip=os.path.join(venv,"bin","pip")
        if os.path.isfile(req) and os.path.isfile(pip):
            log("Installing Python dependencies", 68)
            p=subprocess.run([pip,"install","-q","-r",req],cwd=target,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=600)
            if p.returncode: raise RuntimeError("Dependency installation failed: "+p.stdout.decode("utf-8","replace")[-1000:])
        log("Restarting AMPanel service", 80)
        p=subprocess.run(["systemctl","restart",service+".service"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
        if p.returncode: raise RuntimeError("systemctl restart failed: "+p.stdout.decode("utf-8","replace")[-600:])
        log("Waiting for service health check", 91)
        healthy=False
        env_values={}
        try:
            for line in open(os.path.join(target,".env"),encoding="utf-8"):
                if "=" in line and not line.lstrip().startswith("#"):
                    k,v=line.rstrip("\n").split("=",1); env_values[k]=v.strip().strip('"').strip("'")
        except OSError: pass
        port=env_values.get("PORT","8080")
        prefix=env_values.get("PANEL_URI_PATH","") or "/"
        health_url="http://127.0.0.1:%s%s"%(port,prefix)
        for _ in range(24):
            time.sleep(1.5)
            q=subprocess.run(["systemctl","is-active",service+".service"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            if q.returncode==0 and q.stdout.decode().strip()=="active":
                try:
                    from urllib.request import urlopen
                    with urlopen(health_url,timeout=3) as response:
                        healthy = response.status in (200, 301, 302)
                except Exception:
                    healthy=False
                if healthy: break
        if not healthy: raise RuntimeError("Panel service did not become active after restart")
        archive_name=os.path.basename(archive)
        commit_match=re.search(r"ampanel-github-([0-9a-f]{40})\.zip$", archive_name)
        installed_sha=commit_match.group(1) if commit_match else None
        if installed_sha:
            # Record the installed commit next to app.py so the panel can compare it with GitHub.
            try:
                with open(os.path.join(target,".ampanel-version"),"w",encoding="utf-8") as vf: vf.write(installed_sha+"\n")
            except OSError as err: lines.append({"t":int(time.time()),"m":"Version record skipped: %s"%str(err)[:160]})
        log("Update completed successfully")
        write_state(status,"ok",lines,ok=True,progress=100,step=len(lines),steps=7,finished=int(time.time()),
                    zip=archive_name,sha=installed_sha)
    except Exception as e:
        lines.append({"t":int(time.time()),"m":"Update failed: "+str(e)[:350]})
        try:
            if changed:
                lines.append({"t":int(time.time()),"m":"Restoring previous application files"})
                for dst,old in reversed(changed):
                    try:
                        if old and os.path.exists(old): shutil.copy2(old,dst)
                        elif os.path.exists(dst): os.remove(dst)
                    except OSError as err: lines.append({"t":int(time.time()),"m":"Rollback warning: "+str(err)[:180]})
                subprocess.run(["systemctl","restart",service+".service"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
        except Exception: pass
        write_state(status,"failed",lines,ok=False,progress=progress_value,step=len(lines),steps=7,finished=int(time.time()),error=str(e)[:350],rolled_back=bool(changed))
        raise
    finally:
        shutil.rmtree(backup,ignore_errors=True); shutil.rmtree(stage,ignore_errors=True)

if __name__=="__main__": main()
