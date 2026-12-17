"""Back-up van de instellingen: apps (compose, naam, link, logo) en shares. Geen appdata."""
import base64
import binascii
import os
import time
from . import actions, store
from ..compose import model, validate as compose_check
from ..core import jobs, log, paths, validate
from ..core.errors import Fout
from ..system import shares

KIND = "glassos-backup"
META = ("title", "url", "auto", "appdata", "actief")
APPDATA_ROOTS = ("/srv/glassos/appdata", "/mnt/", "/media/")


def export():
    apps = []
    for name in store.names():
        meta = store.meta(name)
        logo = store.folder(name) / "logo"
        apps.append({"name": name, "compose": store.read(name),
                     "meta": {k: meta[k] for k in META if k in meta},
                     "logo": base64.b64encode(logo.read_bytes()).decode() if meta.get("logo") and logo.is_file() else None})
    log.add("back-up", f"Back-up gemaakt ({len(apps)} apps)")
    return {"soort": KIND, "formaat": 1, "glassos": paths.version(), "gemaakt": int(time.time()),
            "apps": apps, "shares": shares.listing()}


def _appdata(value):
    """Alleen een gewone appdata-plek uit de back-up overnemen."""
    value = os.path.normpath(str(value or ""))
    if value == APPDATA_ROOTS[0] or (value.startswith(APPDATA_ROOTS[1:]) and value.isprintable() and ".." not in value):
        return value
    return None


def _app(item):
    name = validate.check("app", item.get("name"))
    if store.exists(name):
        raise Fout("bestaat al")
    text = item.get("compose")
    if not isinstance(text, str):
        raise Fout("geen compose")
    data = model.form(text)
    if not data["services"]:
        raise Fout("de compose heeft geen services")
    if data["missing"]:
        raise Fout("nog in te vullen: " + ", ".join(m["name"] for m in data["missing"]))
    old = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    meta = {"title": str(old.get("title") or "")[:60], "url": str(old.get("url") or ""),
            "auto": old.get("auto") is True, "actief": old.get("actief", True) is not False, "update": False}
    where = _appdata(old.get("appdata"))
    if where:
        meta["appdata"] = where
    compose_check.validate(text, name, {**actions.env(name), **({"APPDATA": where} if where else {})})
    logo = None
    if item.get("logo"):
        try:
            logo = base64.b64decode(item["logo"], validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise Fout("het logo kon niet worden gelezen")
    store.save(name, text)
    store.set_meta(name, **meta)
    if logo:
        try:
            store.save_logo(name, logo)
        except Fout:
            pass
    if meta["actief"]:
        jobs.start(f"app:{name}", f"{name} installeren", lambda job: actions.up(job, name))
    return name


def _share(item):
    if not shares.installed():
        raise Fout("Samba is nog niet geïnstalleerd")
    name = str(item.get("name") or "")
    if any(s["name"].lower() == name.lower() for s in shares.listing()):
        raise Fout("bestaat al")
    shares.save(name, str(item.get("path") or ""), [str(u) for u in item.get("read") or []],
                [str(u) for u in item.get("write") or []])
    return name


def restore(data):
    """Zet terug wat nog niet bestaat. Bestaande apps en shares blijven onaangeroerd."""
    if not isinstance(data, dict) or data.get("soort") != KIND:
        raise Fout("Dit is geen back-up van glassOS")
    done, skipped = [], []
    for kind, items, work in (("App", data.get("apps"), _app), ("Share", data.get("shares"), _share)):
        for item in items if isinstance(items, list) else []:
            label = f"{kind} {item.get('name', '?') if isinstance(item, dict) else '?'}"
            try:
                if not isinstance(item, dict):
                    raise Fout("onleesbaar")
                done.append(f"{kind} {work(item)}")
            except Fout as error:
                skipped.append(f"{label}: {error}")
    log.add("back-up", f"Back-up teruggezet: {len(done)} onderdelen, {len(skipped)} overgeslagen")
    return {"done": done, "skipped": skipped}
