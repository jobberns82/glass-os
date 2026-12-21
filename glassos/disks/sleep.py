"""Schijven laten slapen (hdparm). Alleen draaiende schijven, nooit de systeemschijf."""
import re
import shutil
import time
from . import info
from ..core import log, paths, run, store, validate
from ..core.errors import Fout

OPTIONS = (0, 5, 10, 20, 30, 60)  # minuten, 0 = uit
REAPPLY = 3600
_applied = {}


def installed():
    return paths.DEV or bool(shutil.which("hdparm"))


def code(minutes):
    """De waarde voor hdparm -S: tot 20 minuten stappen van 5 seconden, daarboven stappen van 30 minuten."""
    if minutes not in OPTIONS:
        raise Fout("Kies een van de vaste tijden")
    return 0 if minutes == 0 else minutes * 12 if minutes <= 20 else 240 + minutes // 30


def rotating(disk):
    flag = paths.p(f"/sys/block/{disk['name']}/queue/rotational")
    try:
        return flag.read_text().strip() != "0"
    except OSError:
        return True


def state(path):
    """'actief', 'slaapt' of None als de schijf dit niet laat uitlezen. Maakt een slapende schijf niet wakker."""
    validate.check("apparaat", path)
    if not installed():
        return None
    result = run.run(["hdparm", "-C", path], timeout=30)
    match = re.search(r"drive state is:\s*(\S+)", result.out)
    if not result.ok or not match:
        return None
    return "slaapt" if match[1].startswith(("standby", "sleeping")) else "actief"


def configured():
    return store.config().get("slaap") or {}


def minutes_for(disk):
    return configured().get(disk["serial"] or disk["name"], 0)


def view(disk):
    """Wat de pagina van een schijf nodig heeft."""
    if disk["system"] or disk["transport"] == "usb" or not rotating(disk):
        return {"mogelijk": False}
    if not installed():
        return {"mogelijk": True, "geinstalleerd": False}
    now = state(disk["path"])
    return {"mogelijk": now is not None, "geinstalleerd": True, "minuten": minutes_for(disk), "opties": list(OPTIONS), "nu": now}


def _apply(disk, minutes):
    run.must(["hdparm", "-S", str(code(minutes)), disk["path"]], "De slaaptijd instellen lukte niet voor deze schijf")
    _applied[disk["path"]] = (minutes, time.time())


def choose(path, minutes):
    disk = info.disk(path)
    if view(disk).get("mogelijk") is not True or not installed():
        raise Fout("Deze schijf kan niet worden laten slapen")
    if minutes not in OPTIONS:
        raise Fout("Kies een van de vaste tijden")
    _apply(disk, minutes)
    chosen = dict(configured())
    chosen[disk["serial"] or disk["name"]] = minutes
    store.set_config(slaap=chosen)
    log.add("schijven", f"{disk['model']}: " + (f"slaapt na {minutes} minuten" if minutes else "slaapstand uit"))


def keep():
    """Zet de gekozen tijden terug na een herstart. Een slapende schijf wordt hiervoor niet wakker gemaakt."""
    chosen = configured()
    if not chosen or not installed():
        return
    for disk in info.disks():
        key = disk["serial"] or disk["name"]
        if disk["system"] or key not in chosen:
            continue
        done = _applied.get(disk["path"])
        if done and done[0] == chosen[key] and time.time() - done[1] < REAPPLY:
            continue
        if state(disk["path"]) == "actief":
            _apply(disk, chosen[key])
