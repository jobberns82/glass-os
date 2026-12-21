"""Routes voor schijven en appdata."""
from .server import route
from ..apps import appdata, store
from ..core import jobs
from ..core.errors import Fout
from ..disks import info, ops, sleep, smart, usage


@route("GET", "/api/disks")
def disks(request):
    found = info.disks()
    for disk in found:
        state = smart.read(disk["path"])
        disk["health"] = state.get("goed") if state.get("ondersteund") else None
        disk["temperature"] = state.get("temperatuur")
    return {"disks": found, "appdata": appdata.mountpoint() or "", "chosen": appdata.chosen(),
            "available": appdata.available(), "smart": smart.installed(), "job": _job()}


def _job():
    job = jobs.get("schijf")
    return job.view() if job else None


def _by_name(name):
    for disk in info.disks():
        if disk["name"] == name:
            return disk
    raise Fout("Deze schijf is niet (meer) aanwezig", 404)


@route("GET", r"/api/disks/([a-z0-9]+)")
def detail(request):
    disk = _by_name(request.args[0])
    # nooit meekijken (tijdelijk aankoppelen) terwijl er aan een schijf gewerkt wordt
    if not disk["system"] and not jobs.busy("schijf"):
        disk = ops.inspect(disk["path"])
    for part in disk["parts"]:
        if part["fstype"] and not part["mounts"]:
            part["suggest"] = ops.suggest_mountpoint(part["label"], part["name"])[5:]
    return {"disk": disk, "smart": smart.read(disk["path"], 60), "sleep": sleep.view(disk), "users": usage.users(disk["mounts"]), "job": _job()}


@route("POST", "/api/disks/sleep")
def set_sleep(request):
    minutes = request.body.get("minutes")
    sleep.choose(request.text("device"), minutes if isinstance(minutes, int) else -1)


@route("POST", "/api/disks/format")
def format_disk(request):
    device = request.text("device")
    disk = ops.inspect(device)
    ops.confirm(disk, request.text("code"), request.get("data") is True)
    partitions = ops.plan(request.get("partitions"))
    jobs.start("schijf", f"{disk['model']} formatteren",
               lambda job: ops.format_disk(job, device, request.text("code"), request.get("data") is True, partitions))


@route("POST", "/api/disks/mount")
def mount(request):
    device = request.text("device")
    info.part(device)
    jobs.start("schijf", f"{device} aankoppelen",
               lambda job: ops.mount(job, device, request.text("name"), readonly=request.get("readonly") is True,
                                     journal=request.get("journal") is True))


@route("POST", "/api/disks/unmount")
def unmount(request):
    mountpoint = request.text("mountpoint")
    jobs.start("schijf", f"{mountpoint} afkoppelen",
               lambda job: ops.unmount(job, mountpoint, request.get("stop") is True))


@route("POST", "/api/appdata")
def choose(request):
    """Verplaatst niets: nieuwe apps gebruiken de nieuwe plek."""
    ops.choose_appdata(request.text("mount"))


@route("GET", "/api/appdata")
def preview(request):
    return {"apps": store.names()}


@route("POST", "/api/smart")
def test(request):
    smart._cache.clear()
