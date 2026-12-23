"""Alleen urgente waarschuwingen. Ze verdwijnen vanzelf met de oorzaak."""
from . import metrics
from ..apps import actions, appdata, store
from ..core import jobs, paths, run
from ..core.errors import Fout
from ..disks import info, smart

FULL = 90
PROBLEMS = {"exited": "is gestopt", "dead": "is gestopt", "created": "is niet gestart", "restarting": "herstart steeds"}


def disks():
    try:
        return info.disks()
    except Fout:
        return []


def mounts(found):
    """(naam, pad) van de systeemschijf en alle aangekoppelde schijven."""
    return [("Systeem", "/")] + [(mount.rsplit("/", 1)[-1], str(paths.p(mount))) for disk in found for part in disk["parts"]
                                 for mount in part["mounts"] if mount.startswith(("/mnt/", "/media/", "/srv/"))]


def current():
    found, present = [], disks()
    for item in metrics.storage(mounts(present)):
        if item["percent"] >= FULL:
            found.append({"tekst": f"{item['name']} is bijna vol ({item['percent']:.0f}%)", "link": "#/schijven"})
    for disk in present:
        state = smart.read(disk["path"])
        if state.get("ondersteund") and not state.get("goed"):
            found.append({"tekst": f"SMART-probleem op {disk['model']}", "link": f"#/schijven/{disk['name']}"})
    if not appdata.available():
        found.append({"tekst": f"De appdata-schijf {appdata.mountpoint()} is niet aangekoppeld", "link": "#/schijven"})
    if store.names():
        try:
            run.api("/version")
        except Fout as error:
            return [*found, {"tekst": str(error), "link": "#/logboek"}]
    for app in actions.overview():
        if not app["wanted"]:
            continue
        busy = jobs.busy(f"app:{app['name']}")  # tijdens een taak staan containers even stil
        problems = [(c["service"], PROBLEMS[c["state"]]) for c in app["containers"]
                    if c["state"] in PROBLEMS and not c["status"].startswith("Exited (0)") and not (busy and c["state"] == "created")]
        if problems:
            found.append({"tekst": f"{app['title']}: container {problems[0][0]} {problems[0][1]}", "link": "#/apps"})
        elif store.meta(app["name"]).get("rechten"):
            found.append({"tekst": f"{app['title']}: rechten konden niet worden gezet", "link": "#/apps"})
    return found
