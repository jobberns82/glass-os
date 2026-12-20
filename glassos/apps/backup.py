"""Back-up van de instellingen: gebruikers, instellingen, apps (compose, naam, link, logo) en shares. Geen appdata.
Elke nacht kan glassOS er zelf een op een schijf naar keuze zetten; terugzetten kan uit zo'n bestand of uit een los bestand."""
import base64
import binascii
import json
import os
import re
import socket
import time
from . import actions, appdata, store
from ..compose import model, validate as compose_check
from ..core import jobs, log, paths, store as config, validate
from ..core.errors import Fout
from ..disks import ops
from ..system import settings, shares, users

KIND = "glassos-backup"
META = ("title", "url", "auto", "appdata", "actief")
APPDATA_ROOTS = ("/srv/glassos/appdata", "/mnt/", "/media/")
FOLDER = "glassos-backup"
KEEP = 7
NIGHT = 3  # uur waarna de nachtelijke back-up mag draaien
NAME = re.compile(r"glassos-backup-[A-Za-z0-9-]+-\d{4}-\d{2}-\d{2}\.json")


def filename():
    host = re.sub(r"[^A-Za-z0-9-]", "", socket.gethostname()) or "server"
    return f"glassos-backup-{host}-{time.strftime('%Y-%m-%d')}.json"


def export():
    apps = []
    for name in store.names():
        meta = store.meta(name)
        logo = store.folder(name) / "logo"
        apps.append({"name": name, "compose": store.read(name),
                     "meta": {k: meta[k] for k in META if k in meta},
                     "logo": base64.b64encode(logo.read_bytes()).decode() if meta.get("logo") and logo.is_file() else None})
    hashed = users.hashes()
    accounts = [{"name": u["name"], "full": u["full"], "uid": u["uid"], "hash": hashed.get(u["name"], "")}
                for u in users.listing()]
    own = {"hostname": socket.gethostname(), "timezone": settings.current()["timezone"]}
    if appdata.chosen():
        own["appdata_mount"] = appdata.mountpoint() or ""
    log.add("back-up", f"Back-up gemaakt ({len(apps)} apps)")
    return {"soort": KIND, "formaat": 2, "glassos": paths.version(), "gemaakt": int(time.time()),
            "gebruikers": accounts, "instellingen": own, "apps": apps, "shares": shares.listing()}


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


def _user(item):
    name = str(item.get("name") or "")
    if any(u["name"] == name for u in users.listing()):
        return None  # bestaat al: niets te doen
    note = users.restore(name, item.get("full"), item.get("uid"), item.get("hash"))
    return f"{name} ({note})" if note else name


def _settings(own):
    """Appdata-plek (alleen als die nog niet gekozen is), servernaam en tijdzone zoals ze waren."""
    done = []
    if not isinstance(own, dict):
        return done
    hostname, zone, mount = own.get("hostname"), own.get("timezone"), own.get("appdata_mount")
    if isinstance(mount, str) and not appdata.chosen():
        try:
            ops.choose_appdata(mount)
        except Fout:
            raise Fout(f"De appdata-schijf {mount} is niet aangekoppeld of niet geschikt. Koppel die eerst aan en probeer het opnieuw.")
        done.append(f"Appdata-plek {mount or 'systeemschijf'}")
    if isinstance(hostname, str) and hostname and hostname != socket.gethostname():
        settings.set_hostname(hostname)
        done.append(f"Servernaam {hostname}")
    if isinstance(zone, str) and zone and zone != settings.current()["timezone"]:
        settings.set_timezone(zone)
        done.append(f"Tijdzone {zone}")
    return done


def restore(data):
    """Zet terug wat nog niet bestaat. Bestaande gebruikers, apps en shares blijven onaangeroerd."""
    if not isinstance(data, dict) or data.get("soort") != KIND:
        raise Fout("Dit is geen back-up van glassOS")
    done, skipped = [], []
    steps = (("Gebruiker", data.get("gebruikers"), _user), ("App", data.get("apps"), _app), ("Share", data.get("shares"), _share))
    done += [f"Instelling {d}" for d in _settings(data.get("instellingen"))]
    for kind, items, work in steps:
        for item in items if isinstance(items, list) else []:
            label = f"{kind} {item.get('name', '?') if isinstance(item, dict) else '?'}"
            try:
                if not isinstance(item, dict):
                    raise Fout("onleesbaar")
                result = work(item)
                if result:
                    done.append(f"{kind} {result}")
            except Fout as error:
                skipped.append(f"{label}: {error}")
    log.add("back-up", f"Back-up teruggezet: {len(done)} onderdelen, {len(skipped)} overgeslagen")
    return {"done": done, "skipped": skipped}


# ---------- automatisch en terugzetten uit een bestand op een schijf ----------

def mount():
    """Waar de nachtelijke back-up heen gaat (aankoppelpunt), of None."""
    return config.config().get("backup_mount") or None


def set_mount(value):
    value = os.path.normpath(str(value or "")) if value else ""
    if value and (not value.startswith(APPDATA_ROOTS[1:]) or ".." in value or not value.isprintable()):
        raise Fout("Kies een schijf onder /mnt of /media")
    if value and not (os.path.ismount(paths.p(value)) or (paths.DEV and paths.p(value).is_dir())):
        raise Fout("Deze schijf is niet aangekoppeld")
    config.set_config(backup_mount=value)
    log.add("back-up", f"Automatische back-up naar {value}" if value else "Automatische back-up uitgezet")
    if value and not jobs.busy("backup"):
        jobs.start("backup", "Back-up maken", lambda job: make())


def make():
    """Schrijf nu een back-up in de gekozen map en houd de laatste KEEP over. Nooit op een schijf die er niet is."""
    where = mount()
    if not where:
        raise Fout("Er is geen schijf gekozen voor de back-up")
    base = paths.p(where)
    if not (os.path.ismount(base) or (paths.DEV and base.is_dir())):
        raise Fout(f"De schijf {where} is niet aangekoppeld")
    folder = base / FOLDER
    folder.mkdir(exist_ok=True)
    os.chmod(folder, 0o700)
    target = folder / filename()
    config.write_json(target, export(), 0o600)
    for old in sorted(p for p in folder.iterdir() if NAME.fullmatch(p.name))[:-KEEP]:
        old.unlink()
    return str(target)


def due():
    """Is het tijd voor de nachtelijke back-up? Eén per dag, na NIGHT uur, en alleen als de schijf er is."""
    where = mount()
    if not where or time.localtime().tm_hour < NIGHT:
        return False
    base = paths.p(where)
    if not (os.path.ismount(base) or (paths.DEV and base.is_dir())):
        return False
    return not (base / FOLDER / filename()).exists()


def found():
    """Back-ups op aangekoppelde schijven, nieuwste eerst."""
    result = []
    for top in ("/mnt", "/media"):
        root = paths.p(top)
        if not root.is_dir():
            continue
        for depth in ("*", "*/*"):
            for folder in root.glob(f"{depth}/{FOLDER}"):
                if folder.is_dir():
                    result += [p for p in folder.iterdir() if NAME.fullmatch(p.name) and p.is_file()]
    result.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"path": "/" + os.path.relpath(p, paths.ROOT), "naam": p.name, "tijd": int(p.stat().st_mtime),
             "grootte": p.stat().st_size} for p in result]


def restore_file(path):
    """Alleen een bestand dat found() zelf aanwijst; nooit een willekeurig pad."""
    if path not in [f["path"] for f in found()]:
        raise Fout("Deze back-up is niet gevonden")
    try:
        data = json.loads(paths.p(path).read_text())
    except (OSError, ValueError):
        raise Fout("Deze back-up kon niet worden gelezen")
    return restore(data)
