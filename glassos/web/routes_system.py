"""Routes voor login, dashboard, gebruikers, shares, updates en de rest."""
import json
import socket
import time
from .server import COOKIE, Raw, route
from ..apps import actions, appdata, backup, images, store as apps, updates as app_updates
from ..core import jobs, log, paths, store
from ..core.errors import Fout
from ..system import (auth, files, metrics, monitor, packages, processes, push, selfupdate, settings, shares, users, warnings)


@route("GET", "/api/session", public=True)
def session(request):
    return {"user": request.user, "version": paths.version(), "host": socket.gethostname(), "appdata": shares.appdata_path(),
            "setup": bool(request.user) and not appdata.chosen()}


@route("POST", "/api/login", public=True)
def login(request):
    token = auth.login(request.text("user").strip(), request.text("password"), request.address)
    request.cookie = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={auth.LIFETIME}"


@route("POST", "/api/logout")
def logout(request):
    auth.logout(request.handler.token())
    request.cookie = f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"


@route("GET", "/api/dashboard")
def dashboard(request):
    return {"live": monitor.brief(), "storage": metrics.storage(warnings.mounts(warnings.disks())),
            "apps": [{k: a[k] for k in ("name", "title", "url", "port", "logo", "state")} for a in actions.overview() if a["pinned"]]}


@route("GET", "/api/warnings")
def alerts(request):
    try:
        new = selfupdate.state()["new"]
    except Fout:
        new = None
    return {"warnings": warnings.current(), "update": new["version"] if new else None}


_attention = {"time": 0, "items": []}


def attention():
    """Wat aandacht vraagt: de metingen zelf en de waarschuwingen van glassOS (die laatste even bewaard)."""
    if time.time() - _attention["time"] > 30:
        try:
            _attention.update(time=time.time(), items=warnings.current())
        except Exception as error:
            _attention["time"] = time.time()
            monitor.warn(repr(error))
    known = set(apps.names())  # een herstartende container van een app staat al bij de waarschuwingen
    return [f for f in monitor.findings() if f.get("herstart") not in known] + _attention["items"]


@route("GET", "/api/attention")
def to_do(request):
    """Voor het dashboard: problemen eerst, daarna wat bijgewerkt kan worden."""
    items = attention()
    waiting = [a["title"] for a in actions.overview() if a["update"]]
    if waiting:
        items.append({"tekst": f"Update voor {waiting[0]}" if len(waiting) == 1 else f"{len(waiting)} app-updates", "link": "#/updates", "update": True})
    count = len(packages.upgradable())
    if count:
        items.append({"tekst": f"{count} systeemupdate{'s' if count > 1 else ''}", "link": "#/updates", "update": True})
    return {"items": items}


@route("GET", "/api/monitor")
def monitor_now(request):
    return {**monitor.snapshot(), "status": attention(), "info": monitor.info()}


@route("GET", "/api/monitor/processes")
def monitor_processes(request):
    return {"processes": processes.listing()}


@route("GET", "/api/monitor/history")
def monitor_history(request):
    return monitor.history(request.query.get("prefix", ""))


@route("POST", "/api/monitor/stop")
def monitor_stop(request):
    processes.terminate(request.get("pid"), request.get("start"), bool(request.get("hard")))


@route("GET", "/api/users")
def list_users(request):
    samba = shares.samba_users() if shares.installed() else []
    return {"users": [{**u, "samba": u["name"] in samba} for u in users.listing()],
            "installed": shares.installed(), "me": request.user}


@route("POST", "/api/users")
def change_user(request):
    name, action = request.text("name"), request.text("action")
    if action == "create":
        users.create(name, request.text("password"), request.text("full"))
    elif action == "change":
        users.change(name, request.text("password"), request.text("full"))
        if request.text("password"):
            auth.end_sessions(name, request.handler.token())
    elif action == "delete":
        users.delete(name, request.user, request.get("home") is True)
        auth.end_sessions(name)
    else:
        raise Fout("Onbekende actie")


@route("GET", "/api/shares")
def list_shares(request):
    samba = shares.installed()
    return {"installed": samba, "visible": shares.visible(), "shares": shares.listing(), "users": [u["name"] for u in users.listing()],
            "samba": shares.samba_users() if samba else [], "host": socket.gethostname(),
            "job": jobs.get("apt").view() if jobs.get("apt") else None}


@route("POST", "/api/shares/inspect")
def inspect_share(request):
    return shares.inspect(request.text("path"), request.get("write") or [])


@route("POST", "/api/shares")
def save_share(request):
    shares.save(request.text("name"), request.text("path"), request.get("read") or [], request.get("write") or [],
                request.get("own") is True, request.get("new") is True)


@route("POST", "/api/shares/many")
def save_many_shares(request):
    shares.save_many(request.get("paths") or [], request.get("read") or [], request.get("write") or [], request.get("own") is True)


@route("POST", "/api/shares/delete")
def delete_share(request):
    shares.delete(request.text("name"))


@route("POST", "/api/shares/password")
def share_password(request):
    shares.set_password(request.text("user"), request.text("password"))


@route("POST", "/api/install")
def install(request):
    packages.install(request.text("what"))


@route("GET", "/api/files")
def list_files(request):
    return files.listing(request.query.get("path", "/"))


@route("POST", "/api/files/folder")
def folder(request):
    files.make_folder(request.text("path"), request.text("name"))


@route("POST", "/api/files/paste")
def paste(request):
    files.paste([str(s) for s in request.get("sources") or []], request.text("path"), request.get("move") is True)


@route("POST", "/api/files/delete")
def delete_files(request):
    files.delete([str(s) for s in request.get("sources") or []])


@route("GET", "/api/updates")
def updates(request):
    try:
        own = selfupdate.state(0 if request.query.get("fresh") else 3600)
    except Fout as error:
        own = {"current": paths.version(), "new": None, "older": [],
               "previous": store.config().get("vorige_versie"), "problem": str(error)}
    job = jobs.get("apt")
    found, problems = [], {}  # problemen: reden -> apps
    for a in actions.overview():
        if a["controle"]:
            problems.setdefault(a["controle"], []).append(a["title"])
        if a["update"]:
            work = jobs.get(f"app:{a['name']}")
            found.append({**{k: a[k] for k in ("name", "title", "logo", "versie")}, "job": work.view() if work else None,
                          "wacht": app_updates.waiting(a["name"])})
    return {"glassos": own, "system": packages.upgradable(), "apps": found,
            "problemen": problems, "zoekt": jobs.busy("zoeken-apps"), "job": job.view() if job else None}


@route("POST", "/api/updates/glassos")
def update_self(request):
    selfupdate.install(request.text("version"))


@route("POST", "/api/updates/rollback")
def rollback(request):
    selfupdate.rollback(request.text("version"))


@route("POST", "/api/updates/refresh")
def refresh(request):
    packages.refresh()


@route("POST", "/api/updates/system")
def upgrade(request):
    packages.upgrade()


@route("GET", "/api/push")
def push_state(request):
    return {"key": push.vapid()[1], "devices": push.devices()}


@route("POST", "/api/push/subscribe")
def push_subscribe(request):
    keys = request.body.get("keys") if isinstance(request.body.get("keys"), dict) else {}
    push.subscribe(request.text("endpoint"), str(keys.get("p256dh", "")), str(keys.get("auth", "")))


@route("POST", "/api/push/unsubscribe")
def push_unsubscribe(request):
    push.unsubscribe(request.text("endpoint"))


@route("POST", "/api/push/test")
def push_test(request):
    if not push.send("glassOS", "Dit is een testmelding. Meldingen werken."):
        raise Fout("De testmelding kwam niet aan. Zie het logboek.")


@route("GET", "/api/images")
def unused_images(request):
    items = images.unused()
    return {"items": items, "total": sum(i["size"] for i in items)}


@route("POST", "/api/images/clean")
def clean_images(request):
    return images.clean()


@route("GET", "/api/settings")
def get_settings(request):
    return {**settings.current(), "user": request.user}


@route("POST", "/api/settings")
def set_settings(request):
    if "hostname" in request.body:
        settings.set_hostname(request.text("hostname"))
    if "timezone" in request.body:
        settings.set_timezone(request.text("timezone"))
    if "security_updates" in request.body:
        packages.set_auto(request.body["security_updates"] is True)


@route("POST", "/api/power")
def power(request):
    settings.power(request.text("what"))


@route("GET", "/api/backup")
def make_backup(request):
    return Raw(json.dumps(backup.export(), indent=1, ensure_ascii=False).encode(), "application/json", backup.filename())


@route("GET", "/api/backup/composes")
def composes_zip(request):
    return Raw(backup.composes_zip(), "application/zip", backup.composes_filename())


@route("POST", "/api/backup/restore", limit=64 * 1024 * 1024)
def restore_backup(request):
    return backup.restore(request.get("backup"))


@route("POST", "/api/password")
def password(request):
    settings.change_password(request.user, request.text("old"), request.text("new"), request.address)
    auth.end_sessions(request.user, request.handler.token())


@route("GET", "/api/log")
def read_log(request):
    return {"entries": log.read()}
