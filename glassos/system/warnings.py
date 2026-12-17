"""Alleen urgente waarschuwingen. Ze verdwijnen vanzelf met de oorzaak."""
from . import metrics
from ..apps import actions, appdata, store
from ..core import paths
from ..core.errors import Fout
from ..disks import info, smart

FULL = 90


def mounts():
    result = [("Systeem", "/")]
    try:
        for disk in info.disks():
            for part in disk["parts"]:
                for mount in part["mounts"]:
                    if mount.startswith(("/mnt/", "/media/", "/srv/")):
                        result.append((mount.rsplit("/", 1)[-1], str(paths.p(mount))))
    except Fout:
        pass
    return result


def current():
    found = []
    for item in metrics.storage(mounts()):
        if item["percent"] >= FULL:
            found.append({"tekst": f"{item['name']} is bijna vol ({item['percent']:.0f}%)", "link": "#/schijven"})
    try:
        for disk in info.disks():
            state = smart.read(disk["path"])
            if state.get("ondersteund") and not state.get("goed"):
                found.append({"tekst": f"SMART-probleem op {disk['model']}", "link": f"#/schijven/{disk['name']}"})
    except Fout:
        pass
    if not appdata.available():
        found.append({"tekst": f"De appdata-schijf {appdata.mountpoint()} is niet aangekoppeld", "link": "#/schijven"})
    for app in actions.overview():
        if not app["wanted"]:
            continue
        stopped = [c for c in app["containers"] if c["state"] in ("exited", "dead", "restarting")
                   and not c["status"].startswith("Exited (0)")]
        if stopped:
            found.append({"tekst": f"{app['title']}: container {stopped[0]['service']} is gestopt", "link": "#/apps"})
        elif store.meta(app["name"]).get("rechten"):
            found.append({"tekst": f"{app['title']}: rechten konden niet worden gezet", "link": "#/apps"})
    return found
