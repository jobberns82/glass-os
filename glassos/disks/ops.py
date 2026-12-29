"""Schijfbewerkingen in vaste volgorde. Bij een fout stopt alles; niets wordt herhaald."""
import functools
import os
import tempfile
import threading
from . import fstab, info, usage
from ..apps import actions, appdata, store
from ..core import log, paths, run, store as config, validate
from ..core.errors import Fout

COUNT_LIMIT = 100_000
_busy = threading.RLock()  # tijdelijk aankoppelen en bewerkingen nooit tegelijk


def exclusive(function):
    @functools.wraps(function)
    def locked(*args, **kwargs):
        with _busy:
            return function(*args, **kwargs)
    return locked


def step(job, args, message):
    job.line("$ " + " ".join(args))
    log.add("schijf", " ".join(args))
    result = run.run(args, timeout=3600)
    for line in (result.out + result.err).splitlines():
        job.line(line)
    if not result.ok:
        detail = (result.err or result.out).strip().splitlines()
        raise Fout(f"{message}: {detail[-1] if detail else 'onbekende fout'}")
    return result.out


def count(directory):
    files = 0
    for _, _, names in os.walk(directory):
        files += len(names)
        if files >= COUNT_LIMIT:
            break
    return files


@exclusive
def peek(part):
    """Aantal bestanden en gebruikte ruimte, zonder iets op de schijf te wijzigen."""
    if part["mounts"]:
        return {"files": count(paths.p(part["mounts"][0])), "used": part["used"], "known": True}
    if not part["fstype"]:
        return {"files": 0, "used": 0, "known": True}
    with tempfile.TemporaryDirectory() as temp:
        option = "ro,noload" if part["fstype"].startswith("ext") else "ro"
        if not run.run(["mount", "-o", option, part["path"], temp], timeout=60).ok:
            return {"files": 0, "used": 0, "known": False}
        try:
            stats = os.statvfs(temp)
            used = (stats.f_blocks - stats.f_bfree) * stats.f_frsize
            entries = [e for e in os.listdir(temp) if e != "lost+found"]
            return {"files": count(temp) if entries else 0, "used": used, "known": True}
        finally:
            run.run(["umount", temp], timeout=60)


def inspect(device):
    """Alles wat vooraf getoond wordt, met de redenen om te weigeren."""
    disk = info.disk(device)
    parts = [{**p, **peek(p)} for p in disk["parts"]]
    in_use = usage.users(disk["mounts"])
    refuse = ""
    if disk["system"]:
        refuse = "Dit is de systeemschijf"
    elif disk["readonly"]:
        refuse = "Deze schijf is alleen-lezen"
    elif in_use["appdata"] or in_use["apps"] or in_use["shares"]:
        refuse = "Deze schijf wordt gebruikt door " + ", ".join(
            (["de appdata"] if in_use["appdata"] else []) + in_use["apps"] + in_use["shares"])
    elif disk["mounts"]:
        refuse = "Deze schijf is aangekoppeld. Koppel hem eerst af."
    has_data = any(p["files"] or not p["known"] for p in parts)
    return {**disk, "parts": parts, "refuse": refuse, "data": has_data, "code": confirm_code(disk)}


def confirm_code(disk):
    return (disk["serial"] or disk["name"])[-4:]


def confirm(disk, code, data_confirmed):
    if disk["refuse"]:
        raise Fout(disk["refuse"])
    if str(code).strip().lower() != disk["code"].lower():
        raise Fout("De ingetypte tekens kloppen niet. Er is niets gewist.")
    if disk["data"] and data_confirmed is not True:
        raise Fout("Op deze schijf staat data. Bevestig eerst apart dat die gewist mag worden.")


def plan(partitions):
    """[{label, gb}] -> gecontroleerd; de laatste mag 'rest' zijn (gb = 0)."""
    partitions = partitions or [{"label": "Data", "gb": 0}]
    if not 1 <= len(partitions) <= 8:
        raise Fout("Kies 1 tot 8 partities")
    result = []
    for index, item in enumerate(partitions):
        label = validate.check("label", item.get("label", "").strip())
        gb = int(item.get("gb") or 0)
        if gb <= 0 and index != len(partitions) - 1:
            raise Fout("Alleen de laatste partitie kan de resterende ruimte krijgen")
        result.append({"label": label, "gb": max(gb, 0)})
    return result


def _partition_path(device, number):
    return f"{device}p{number}" if device[-1].isdigit() else f"{device}{number}"


@exclusive
def format_disk(job, device, code, data_confirmed, partitions=None):
    """Nieuwe partitietabel met ext4 en aankoppelen via UUID."""
    partitions = plan(partitions)
    disk = inspect(device)
    confirm(disk, code, data_confirmed)
    total = sum(p["gb"] for p in partitions) * 1000**3
    if total >= disk["size"]:
        raise Fout("De partities zijn samen groter dan de schijf")
    for old in disk["parts"]:
        if old["uuid"]:
            fstab.remove(old["uuid"])
        if old["path"] != device:
            step(job, ["wipefs", "-a", old["path"]], "Oude gegevens wissen mislukt")
    step(job, ["wipefs", "-a", device], "Oude gegevens wissen mislukt")
    step(job, ["parted", "-s", device, "mklabel", "gpt"], "Partitietabel maken mislukt")
    start = 1
    for item in partitions:
        end = start + item["gb"] * 1000**3 // 1024**2 if item["gb"] else None
        step(job, ["parted", "-s", "-a", "optimal", device, "mkpart", "glassos", "ext4",
                   f"{start}MiB", f"{end}MiB" if end else "100%"], "Partitie maken mislukt")
        start = end
    step(job, ["partprobe", device], "Partitietabel opnieuw lezen mislukt")
    step(job, ["udevadm", "settle"], "Wachten op de schijf mislukt")
    for number, item in enumerate(partitions, 1):
        path = _partition_path(device, number)
        step(job, ["mkfs.ext4", "-F", "-L", item["label"], path], "Formatteren mislukt")
        step(job, ["udevadm", "settle"], "Wachten op de schijf mislukt")
        _, created = info.part(path)
        if created["fstype"] != "ext4" or not created["uuid"]:
            raise Fout("Na het formatteren is het bestandssysteem niet leesbaar")
        step(job, ["e2fsck", "-n", path], "Controle van het nieuwe bestandssysteem mislukt")
        mount(job, path, fresh=True)  # naam volgt het label; bezet krijgt het een nummer erachter


def suggest_mountpoint(label, fallback="schijf"):
    base = "".join(c for c in label if c.isalnum() or c in " _.-").strip(" .") or fallback
    name, number = base, 2
    used = {e["target"] for e in fstab.entries()}
    while True:
        target = fstab.TARGET + name
        folder = paths.p(target)
        if target not in used and not (folder.is_dir() and (os.path.ismount(folder) or any(folder.iterdir()))):
            return target
        name, number = f"{base} {number}", number + 1


def check_mountpoint(target):
    name = target[len(fstab.TARGET):] if target.startswith(fstab.TARGET) else ""
    if not name or "/" in name or name in (".", "..") or not name.isprintable():
        raise Fout("Kies een naam direct onder /mnt")
    folder = paths.p(target)
    taken = target in {e["target"] for e in fstab.entries()}
    if taken or (folder.is_dir() and (os.path.ismount(folder) or any(folder.iterdir()))):
        raise Fout(f"{target} is al in gebruik of niet leeg")
    return target


def lock(folder):
    """Lege aankoppelmap vergrendelen: zonder schijf kan niets er in schrijven."""
    run.run(["chattr", "+i", str(folder)])


@exclusive
def mount(job, device, label="", fresh=False, readonly=False, journal=False):
    disk, part = info.part(device)
    if part["mounts"]:
        raise Fout("Deze partitie is al aangekoppeld")
    if not part["fstype"] or not part["uuid"]:
        raise Fout("Op deze partitie staat geen bestandssysteem dat kan worden aangekoppeld")
    if part["fstype"].startswith("ext") and not readonly and not fresh:
        unclean = "needs_recovery" in run.run(["dumpe2fs", "-h", device], timeout=300).out
        if unclean and not journal:
            raise Fout("Deze schijf is niet netjes afgekoppeld. Er is niets gewijzigd. Kies bij Aankoppelen "
                       "'Journaal bijwerken' om Linux dat te laten afhandelen, of koppel hem alleen-lezen aan.")
        check = None if unclean else run.run(["e2fsck", "-n", device], timeout=3600)
        if check and check.code >= 124:  # geen uitslag van e2fsck zelf, maar niet op tijd klaar of niet te starten
            raise Fout("De schijf kon niet worden gecontroleerd: " + check.err)
        if check and check.code & 4:
            raise Fout("Het bestandssysteem is niet in orde. Er is niets gerepareerd en niets gewijzigd. "
                       "Je kunt de schijf alleen-lezen aankoppelen om je bestanden te bekijken.",
                       data={"readonly": True})
    existing = fstab.find(part["uuid"])
    target = existing["target"] if existing else check_mountpoint(
        fstab.TARGET + label.strip() if label.strip() else suggest_mountpoint(part["label"], disk["name"]))
    folder = paths.p(target)
    created = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    lock(folder)
    if readonly:
        option = "ro,noload" if part["fstype"].startswith("ext") else "ro"
        step(job, ["mount", "-o", option, device, str(folder)], "Aankoppelen mislukt")
        return target
    before = fstab.read()
    if not existing:
        fstab.add(part["uuid"], target, part["fstype"])
    try:
        step(job, ["mount", str(folder)], "Aankoppelen mislukt. Er is niets aan de bestanden veranderd")
        if not info.is_mounted(target) and not paths.DEV:
            raise Fout("De schijf is na het aankoppelen niet zichtbaar")
    except Fout:
        if not existing:
            fstab.write(before)
        if created:
            run.run(["chattr", "-i", str(folder)])
            folder.rmdir()
        raise
    if fresh:  # alleen een net geformatteerde, lege schijf krijgt de gewone gebruiker als eigenaar
        os.chown(folder, 1000, 1000) if not paths.DEV else None
    wait_for_docker(target)
    return target


def choose_appdata(mount):
    """Kies de schijf voor appdata. Bestaande apps houden hun eigen plek."""
    valid = [m for d in info.disks() if not d["system"] for p in d["parts"] for m in p["mounts"]
             if p["fstype"].startswith(("ext", "xfs", "btrfs"))]
    if mount and mount not in valid:
        raise Fout("Kies een aangekoppelde schijf met ext4, xfs of btrfs")
    for name in store.names():
        if not store.meta(name).get("appdata"):
            store.set_meta(name, appdata=str(appdata.root()))
    os.makedirs(paths.p(mount) / "appdata" if mount else paths.p(appdata.SYSTEM), exist_ok=True)
    config.set_config(appdata_mount=mount)
    wait_for_docker(mount)
    log.add("appdata", f"Appdata staat nu op {mount or 'de systeemschijf'}")


def wait_for_docker(mountpoint):
    """Docker start pas na de appdata-schijf."""
    dropin = paths.p("/etc/systemd/system/docker.service.d/glassos.conf")
    chosen = appdata.mountpoint()
    if not chosen:
        dropin.unlink(missing_ok=True)
    else:
        unit = run.run(["systemd-escape", "-p", "--suffix=mount", chosen]).out.strip()
        if not unit:
            return
        dropin.parent.mkdir(parents=True, exist_ok=True)
        dropin.write_text(f"[Unit]\nWants={unit}\nAfter={unit}\n")
    run.run(["systemctl", "daemon-reload"])


def _start_again(names):
    """Afkoppelen ging niet door: zet de gestopte apps weer aan."""
    for name in names:
        if store.meta(name).get("actief", True):
            run.run(actions.command(name, "start"), env=actions.env(name))


@exclusive
def unmount(job, mountpoint, stop_apps=False):
    disk, part = next(((d, p) for d in info.disks() for p in d["parts"] if mountpoint in p["mounts"]), (None, None))
    if not part:
        raise Fout("Deze schijf is niet aangekoppeld")
    if disk["system"]:
        raise Fout("De systeemschijf kan niet worden afgekoppeld")
    used = usage.users([mountpoint])
    stop = list(used["apps"])
    if used["appdata"]:
        stop = store.names()
    if stop and not stop_apps:
        raise Fout("Deze schijf wordt gebruikt door: " + ", ".join(stop))
    try:
        for name in stop:
            actions.compose(job, name, "stop")
    except Fout:
        _start_again(stop)
        raise
    for share in used["shares"]:
        run.run(["smbcontrol", "smbd", "close-share", share])
    job.line(f"$ umount {mountpoint}")
    result = run.run(["umount", str(paths.p(mountpoint))], timeout=120)
    if not result.ok:
        busy = usage.processes(mountpoint)
        _start_again(stop)
        raise Fout("Afkoppelen lukt niet. " + (
            "Nog in gebruik door: " + ", ".join(busy) if busy else (result.err or "").strip()))
    log.add("schijf", f"{mountpoint} afgekoppeld")
    if not fstab.remove(part["uuid"]) and fstab.find(part["uuid"]):
        job.notes.append("Deze schijf staat met een eigen regel in fstab en komt na herstarten weer terug.")
