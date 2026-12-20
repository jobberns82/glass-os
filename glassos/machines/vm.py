"""Virtuele machines met libvirt (KVM/QEMU) op het standaard NAT-netwerk van libvirt.

libvirt is de bron: wat glassOS zelf bewaart, is alleen het soort systeem en de opslagplek.
"""
import os
import re
import shutil
import urllib.parse
import urllib.request
from ..core import jobs, log, paths, run, store
from ..core.errors import Fout
from ..disks import info
from ..system import files

VIRSH = ["virsh", "-c", "qemu:///system"]
NAME = r"[a-z0-9][a-z0-9-]{0,30}"
ISO = r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}\.iso"
SYSTEM_PLACE = "/srv/glassos"
GB = 1024**3

# Een voorstel per systeem; alles is aan te passen bij het maken.
SYSTEMS = {
    "win11": {"title": "Windows 11", "osinfo": "win11", "memory": 8, "cpus": 4, "disk": 80, "windows": True},
    "win10": {"title": "Windows 10", "osinfo": "win10", "memory": 4, "cpus": 2, "disk": 64, "windows": True},
    "linux": {"title": "Linux met bureaublad", "osinfo": "linux2022", "memory": 4, "cpus": 2, "disk": 32},
    "server": {"title": "Linux zonder scherm", "osinfo": "linux2022", "memory": 2, "cpus": 2, "disk": 20},
}


def virsh(*args, timeout=60):
    return run.run([*VIRSH, *args], timeout=timeout)


def _meta_file(name):
    return paths.data() / "machines" / f"{name}.json"


def meta(name):
    return store.read_json(_meta_file(name), {})


def check_name(name):
    if not re.fullmatch(NAME, str(name or "")):
        raise Fout("Gebruik voor de naam kleine letters, cijfers en streepjes (maximaal 31 tekens)")
    return name


# Opslag

def places():
    """Aangekoppelde schijven (niet de systeemschijf) en als laatste de systeemschijf."""
    found = []
    for disk in info.disks():
        if disk["system"]:
            continue
        for part in disk["parts"]:
            if part["fstype"] and part["fstype"].startswith(("ext", "xfs", "btrfs")):
                found += [{"mount": m, "label": part["label"] or m.rsplit("/", 1)[-1], "system": False} for m in part["mounts"]]
    found.append({"mount": "", "label": "Systeemschijf", "system": True})
    for place in found:
        place["free"] = _free(folder(place["mount"]))
    return found


def folder(mount):
    return paths.p(mount or SYSTEM_PLACE) / "machines"


def _free(path):
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return 0


def _place(mount):
    mount = str(mount or "")
    if mount not in [p["mount"] for p in places()]:
        raise Fout("Kies een aangekoppelde schijf")
    return mount


# Klaar voor gebruik

def problem():
    """Een begrijpelijke reden als machines hier niet kunnen draaien, anders None."""
    if not paths.DEV and not os.path.exists("/dev/kvm"):
        return "Virtualisatie staat uit. Zet SVM (AMD) of VT-x (Intel) aan in het BIOS van de server."
    if not virsh("version").ok:
        return "libvirt reageert niet. Herstart de server of installeer glassOS opnieuw."
    return None


def _network():
    """Het standaard NAT-netwerk aanzetten en verkeer langs de firewall van Docker toelaten."""
    state = virsh("net-info", "default")
    if not state.ok:
        raise Fout("Het netwerk voor machines ontbreekt (libvirt-netwerk 'default')")
    fields = dict(line.split(":", 1) for line in state.out.splitlines() if ":" in line)
    if fields.get("Active", "").strip() != "yes":
        started = virsh("net-start", "default")
        if not started.ok and "Address already in use" in started.err:
            raise Fout("Het netwerk voor machines kan niet starten: een andere dienst (zoals AdGuard of Pi-hole) "
                       "luistert op poort 53 van alle adressen. Laat die dienst alleen op het adres van de server luisteren.")
        if not started.ok:
            raise Fout(f"Netwerk voor machines starten mislukt: {(started.err or started.out).strip()}")
    if fields.get("Autostart", "").strip() != "yes":
        virsh("net-autostart", "default")
    bridge = fields.get("Bridge", "").strip() or "virbr0"
    # Docker zet doorsturen standaard op weigeren; DOCKER-USER is de plek die Docker hiervoor bedoelt.
    if run.run(["iptables", "-n", "-L", "DOCKER-USER"]).ok:
        for rule in (["-i", bridge, "-j", "ACCEPT"],
                     ["-o", bridge, "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"]):
            if not run.run(["iptables", "-C", "DOCKER-USER", *rule]).ok:
                run.must(["iptables", "-I", "DOCKER-USER", *rule], "Netwerk voor machines openzetten mislukt")


# Overzicht

def _states():
    listing = virsh("list", "--all")
    states = {}
    for line in listing.out.splitlines()[2:]:
        parts = line.split(None, 2)
        if len(parts) == 3:
            states[parts[1]] = parts[2].strip()
    return states


def overview():
    states = _states()
    machines = []
    for name in sorted(states):
        own = meta(name)
        state = states[name]
        machines.append({
            "name": name, "system": own.get("system", ""), "title": SYSTEMS.get(own.get("system"), {}).get("title", "Onbekend"),
            "state": "aan" if state == "running" else "pauze" if state == "paused" else "uit",
            "memory": own.get("memory"), "cpus": own.get("cpus"), "disk": own.get("disk"),
            "place": own.get("place", ""), "iso": bool(own.get("iso"))})
    return machines


# Maken

def _limits():
    try:
        with open("/proc/meminfo") as handle:
            total = int(handle.readline().split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        total = 0
    return total, os.cpu_count() or 1


def _number(value, low, high, label):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Fout(f"Vul bij {label} een getal in") from None
    if not low <= number <= high:
        raise Fout(f"{label} moet tussen {low} en {high} liggen")
    return number


def _iso(path):
    real = files.resolve(path)
    if real.suffix.lower() != ".iso" or not real.is_file():
        raise Fout("Kies een ISO-bestand")
    if "," in str(real):
        raise Fout("Het pad van de ISO mag geen komma bevatten")
    return real


def create(values):
    name = check_name(values.get("name"))
    kind = SYSTEMS.get(values.get("system"))
    if not kind:
        raise Fout("Kies een systeem")
    if name in _states():
        raise Fout(f"Er bestaat al een machine {name}")
    total, cores = _limits()
    memory = _number(values.get("memory"), 1, max(1, total // GB) if total else 512, "Geheugen (GB)")
    cpus = _number(values.get("cpus"), 1, cores, "Kernen")
    size = _number(values.get("disk"), 8, 8192, "Schijf (GB)")
    place = _place(values.get("place"))
    iso = _iso(values.get("iso"))
    target = folder(place) / name
    if "," in str(target):
        raise Fout("Het pad van de opslag mag geen komma bevatten")
    if target.exists():
        raise Fout(f"De map {target} bestaat al")
    if _free(target) < size * GB:
        raise Fout("Op deze schijf is niet genoeg ruimte voor de virtuele schijf")

    def work(job):
        problem_text = problem()
        if problem_text:
            raise Fout(problem_text)
        _network()
        target.mkdir(parents=True)
        disk = target / "schijf.qcow2"
        try:
            run.must(["qemu-img", "create", "-f", "qcow2", disk, f"{size}G"], "Virtuele schijf maken mislukt")
            windows = kind.get("windows")
            command = [
                "virt-install", "--connect", "qemu:///system", "--name", name,
                "--memory", str(memory * 1024), "--vcpus", str(cpus), "--osinfo", kind["osinfo"],
                "--disk", f"path={disk},format=qcow2,bus={'sata' if windows else 'virtio'}",
                "--cdrom", str(iso), "--network", f"network=default,model={'e1000e' if windows else 'virtio'}",
                "--graphics", "vnc,listen=127.0.0.1", "--boot", "uefi", "--noautoconsole", "--wait", "0"]
            if windows:
                command += ["--tpm", "backend.type=emulator,backend.version=2.0,model=tpm-crb"]
            code = run.stream(command, job.line)
            if code:
                raise Fout("De machine maken mislukt. Zie het logboek van de taak.")
        except Fout:
            shutil.rmtree(target, ignore_errors=True)
            raise
        store.write_json(_meta_file(name), {"system": values["system"], "place": place, "folder": str(target),
                                            "memory": memory, "cpus": cpus, "disk": size, "iso": str(iso)})
        log.add("machine", f"Machine {name} gemaakt ({kind['title']})")

    return jobs.start(f"machine:{name}", f"{name} maken", work)


# Acties

def _cdrom(name):
    listing = virsh("domblklist", name, "--details")
    for line in listing.out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "cdrom":
            return parts[2]
    return None


def action(name, what):
    check_name(name)
    states = _states()
    if name not in states:
        raise Fout("Deze machine bestaat niet", 404)
    titles = {"start": "starten", "stop": "afsluiten", "off": "uitzetten", "restart": "herstarten",
              "eject": "ISO uitwerpen", "delete": "verwijderen"}
    if what not in titles:
        raise Fout("Onbekende actie")
    if what == "delete" and states[name] != "shut off":
        raise Fout("Zet de machine eerst uit")

    def work(job):
        if what == "start":
            problem_text = problem()
            if problem_text:
                raise Fout(problem_text)
            _network()
            run.must([*VIRSH, "start", name], "Starten mislukt")
        elif what == "stop":
            run.must([*VIRSH, "shutdown", name], "Afsluiten mislukt")
            job.notes.append("Het systeem in de machine sluit zelf af. Reageert het niet, kies dan Uitzetten.")
        elif what == "off":
            run.must([*VIRSH, "destroy", name], "Uitzetten mislukt")
        elif what == "restart":
            run.must([*VIRSH, "reboot", name], "Herstarten mislukt")
        elif what == "eject":
            target = _cdrom(name)
            if not target:
                raise Fout("Deze machine heeft geen cd-station")
            live = ["--live"] if _states().get(name) == "running" else []
            run.must([*VIRSH, "change-media", name, target, "--eject", "--config", *live], "Uitwerpen mislukt")
            store.write_json(_meta_file(name), {**meta(name), "iso": ""})
        elif what == "delete":
            run.must([*VIRSH, "undefine", name, "--nvram", "--tpm"], "Verwijderen mislukt")
            own = paths.Path(meta(name).get("folder") or "")
            if own.name == name and own.parent.name == "machines" and own.is_dir():
                shutil.rmtree(own)
            _meta_file(name).unlink(missing_ok=True)
        log.add("machine", f"Machine {name}: {titles[what]}")

    return jobs.start(f"machine:{name}", f"{name} {titles[what]}", work)


def vnc_port(name):
    check_name(name)
    result = virsh("vncdisplay", name)
    match = re.search(r":(\d+)\s*$", result.out.strip()) if result.ok else None
    if not match:
        raise Fout("De machine staat uit")
    return 5900 + int(match.group(1))


# ISO-bestanden

def isos():
    found = []
    for place in places():
        base = folder(place["mount"]) / "iso"
        if base.is_dir():
            for item in sorted(base.glob("*.iso")):
                found.append({"path": "/" + str(item.relative_to(paths.ROOT)),
                              "name": item.name, "size": item.stat().st_size, "place": place["label"]})
    return found


def _iso_target(mount, filename):
    if not re.fullmatch(ISO, filename or ""):
        raise Fout("Gebruik een bestandsnaam die eindigt op .iso, zonder spaties of bijzondere tekens")
    target = folder(_place(mount)) / "iso" / filename
    if target.exists():
        raise Fout(f"{filename} staat er al")
    return target


def receive(stream, length, mount, filename):
    """Een geüploade ISO in delen wegschrijven; een afgebroken upload laat niets achter."""
    target = _iso_target(mount, filename)
    if length <= 0:
        raise Fout("Leeg bestand")
    if _free(target) < length:
        raise Fout("Op deze schijf is niet genoeg ruimte")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{filename}.deel")
    try:
        with open(partial, "wb") as handle:
            left = length
            while left:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    raise Fout("De upload is afgebroken")
                handle.write(chunk)
                left -= len(chunk)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    log.add("machine", f"ISO {filename} geüpload")


def download(url, mount):
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if parts.scheme != "https" or not parts.netloc:
        raise Fout("Gebruik een link die begint met https://")
    filename = urllib.parse.unquote(parts.path.rsplit("/", 1)[-1])
    target = _iso_target(mount, filename)

    def work(job):
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f".{filename}.deel")
        try:
            request = urllib.request.Request(parts.geturl(), headers={"User-Agent": "glassOS"})
            with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as handle:
                size = int(response.headers.get("Content-Length") or 0)
                if size and _free(target) < size:
                    raise Fout("Op deze schijf is niet genoeg ruimte")
                done, shown = 0, -1
                while chunk := response.read(1 << 20):
                    handle.write(chunk)
                    done += len(chunk)
                    step = done * 10 // size if size else done // (500 << 20)
                    if step != shown:
                        shown = step
                        job.line(f"{done * 100 // size} %" if size else f"{done // (1 << 20)} MB")
            os.replace(partial, target)
        except OSError as error:
            raise Fout(f"Downloaden mislukt: {error}") from None
        finally:
            partial.unlink(missing_ok=True)
        log.add("machine", f"ISO {filename} gedownload")

    return jobs.start("iso", f"{filename} downloaden", work)
