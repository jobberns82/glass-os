"""Monitor: live cijfers met korte geschiedenis.

Processor (ook per kern), geheugen, netwerk, schijfsnelheid, temperaturen, GPU en containers.
Alles komt uit /proc, /sys (zie sensors.py) en de Docker-socket en wordt alleen gelezen.
Een achtergrondtaak meet elke 5 seconden en bewaart gemiddelden voor 5 minuten, 1 uur en 24 uur.
Schijven worden hier nooit uitgelezen via SMART, zodat een slapende schijf niet wakker wordt.
"""
import os
import socket
import threading
import time
from collections import deque
from . import metrics, sensors
from ..core import log, paths, run
from ..core.errors import Fout

TICK = 5                   # seconden tussen twee metingen van het systeem
CONTAINER_EVERY = 10       # seconden tussen twee metingen van de containers
# (naam, metingen per punt, aantal punten): 5 min per 5 s, 1 uur per 30 s, 24 uur per 5 min
RANGES = (("5m", 1, 60), ("1u", 6, 120), ("24u", 60, 288))
KEEP = 24 * 3600
LIMITS = {"cpu": 90, "gpu": 95, "nvme": 75}   # graden waarboven aandacht nodig is
SPARK = ("cpu", "mem.pct", "net.down", "net.up", "disk.read", "disk.write", "cpu.temp", "gpu.0.busy")

_lock = threading.RLock()
_containers_lock = threading.Lock()
_measuring = threading.Lock()   # twee metingen tegelijk geven verkeerde snelheden
_series = {}
_prev = {}
_counters = {}               # container-id -> (tijd, tellers) van de vorige meting
_latest = {}
_threads = []
_errors = {}
_cache = {}


class Series:
    """Gemiddelden voor drie bereiken, elk in een ring met een vast aantal punten."""

    def __init__(self):
        self.rings = [deque(maxlen=n) for _, _, n in RANGES]
        self.sums = [0.0] * len(RANGES)
        self.counts = [0] * len(RANGES)
        self.seen = time.time()

    def add(self, value, repeat=1):
        for _ in range(repeat):
            for i, (_, per, _points) in enumerate(RANGES):
                self.sums[i] += value
                self.counts[i] += 1
                if self.counts[i] >= per:
                    self.rings[i].append(round(self.sums[i] / self.counts[i], 3))
                    self.sums[i], self.counts[i] = 0.0, 0
        self.seen = time.time()


def record(key, value, repeat=1):
    if value is None:
        return
    with _lock:
        _series.setdefault(key, Series()).add(float(value), repeat)


# --- Meten ---

def sample():
    """Eén meting van het systeem."""
    with _measuring:
        _sample()


def _sample():
    now = time.monotonic()
    cpus = os.cpu_count() or 1
    stat = sensors.parse_stat(sensors.read(f"{sensors.PROC}/stat"))
    mem = sensors.memory(sensors.parse_meminfo(sensors.read(f"{sensors.PROC}/meminfo")))
    nets, disks = sensors.parse_net(sensors.read(f"{sensors.PROC}/net/dev")), sensors.parse_disks(sensors.read(f"{sensors.PROC}/diskstats"))
    temps, fans = sensors.hwmon()
    gpu_list = sensors.gpus()
    with _lock:
        old = _prev.get("host")
        _prev["host"] = {"time": now, "stat": stat, "nets": nets, "disks": disks}
    uptime = sensors.number(sensors.read(f"{sensors.PROC}/uptime").split(" ")[0].split(".")[0]) or 0
    cores = sorted((k for k in stat if k != "cpu"), key=lambda k: int(k[3:]))
    cpu_now = {"total": 0.0, "user": 0.0, "system": 0.0, "iowait": 0.0}
    core_usage, down, up, interfaces, devices, read_rate, write_rate = [], 0.0, 0.0, [], [], 0.0, 0.0
    if old:
        span = max(now - old["time"], 0.001)
        if "cpu" in stat and "cpu" in old["stat"]:
            cpu_now = sensors.usage(old["stat"]["cpu"], stat["cpu"])
        core_usage = [sensors.usage(old["stat"][k], stat[k])["total"] if k in old["stat"] else 0.0 for k in cores]
        for name, item in nets.items():
            before = old["nets"].get(name)
            rx = max(0.0, (item["rx"] - before["rx"]) / span) if before else 0.0
            tx = max(0.0, (item["tx"] - before["tx"]) / span) if before else 0.0
            speed = sensors.number(sensors.read(f"{sensors.SYS}/class/net/{name}/speed"))
            interfaces.append({"name": name, "down": rx, "up": tx, "speed": speed if speed and speed > 0 else None})
            down, up = down + rx, up + tx
        for name, item in sorted(disks.items()):
            before = old["disks"].get(name)
            r = max(0.0, (item["read"] - before["read"]) / span) if before else 0.0
            w = max(0.0, (item["write"] - before["write"]) / span) if before else 0.0
            busy = min(100.0, max(0.0, 100 * (item["ms"] - before["ms"]) / (span * 1000))) if before else 0.0
            devices.append({"name": name, "read": r, "write": w, "busy": round(busy, 1)})
            read_rate, write_rate = read_rate + r, write_rate + w
    else:
        core_usage = [0.0] * len(cores)
    load = os.getloadavg()
    cpu_value = sensors.cpu_temp(temps)
    freq = sensors.frequency()
    snapshot = {"time": time.time(), "uptime": uptime, "host": socket.gethostname(),
                "cpu": {**cpu_now, "cores": core_usage, "count": cpus, "freq": freq, "load": list(load), "temp": cpu_value},
                "mem": mem, "net": {"down": down, "up": up, "interfaces": interfaces},
                "disk": {"read": read_rate, "write": write_rate, "devices": devices},
                "temps": temps, "fans": fans, "gpus": gpu_list}
    with _lock:
        _latest.update(snapshot)
    if old:
        record("cpu", cpu_now["total"])
        for key in ("user", "system", "iowait"):
            record(f"cpu.{key}", cpu_now[key])
        for i, value in enumerate(core_usage):
            record(f"cpu.core.{i}", value)
        record("net.down", down)
        record("net.up", up)
        for item in interfaces:
            record(f"net.{item['name']}.down", item["down"])
            record(f"net.{item['name']}.up", item["up"])
        record("disk.read", read_rate)
        record("disk.write", write_rate)
        for item in devices:
            for key in ("read", "write", "busy"):
                record(f"disk.{item['name']}.{key}", item[key])
    record("cpu.load", load[0])
    record("cpu.freq", freq)
    record("cpu.temp", cpu_value)
    record("mem", mem["used"])
    record("mem.pct", mem["percent"])
    record("swap", mem["swap_used"])
    for sensor in temps:
        record(sensor["key"], sensor["value"])
    for fan in fans:
        record(fan["key"], fan["value"])
    for gpu in gpu_list:
        for key, field in (("busy", "busy"), ("vram", "vram_used"), ("temp", "temp"), ("power", "power"), ("clock", "clock")):
            record(f"gpu.{gpu['index']}.{key}", gpu[field])


def container_usage(stats):
    """Tellers en geheugen uit het antwoord van Docker, geteld zoals 'docker stats' dat doet."""
    mem = stats.get("memory_stats") or {}
    detail = mem.get("stats") or {}
    cache = detail.get("inactive_file", detail.get("total_inactive_file", 0))
    disk = {"read": 0, "write": 0}
    for row in (stats.get("blkio_stats") or {}).get("io_service_bytes_recursive") or []:
        kind = row.get("op", "").lower()
        if kind in disk:
            disk[kind] += row.get("value", 0)
    nets = (stats.get("networks") or {}).values()
    return {"cpu": ((stats.get("cpu_stats") or {}).get("cpu_usage") or {}).get("total_usage", 0),
            "mem": max(0, mem.get("usage", 0) - cache),
            "rx": sum(n.get("rx_bytes", 0) for n in nets), "tx": sum(n.get("tx_bytes", 0) for n in nets), **disk}


def container_row(item):
    labels, status, state = item.get("Labels") or {}, item.get("Status", ""), item.get("State", "")
    health = "niet gezond" if "(unhealthy)" in status else "gezond" if "(healthy)" in status else "starten" if "starting)" in status else ""
    return {"name": (item.get("Names") or [item["Id"][:12]])[0].lstrip("/"), "project": labels.get("com.docker.compose.project", ""),
            "service": labels.get("com.docker.compose.service", ""), "state": state, "status": status, "health": health,
            "image": item.get("Image", ""), "restarts": 0, "cpu": 0.0, "mem": 0, "net": 0.0, "rx": 0.0, "tx": 0.0, "read": 0.0, "write": 0.0}


def sample_containers():
    """Eén meting van alle containers. Antwoordt Docker niet, dan is de lijst leeg en staat 'docker' op False."""
    with _containers_lock:
        try:
            listing = run.api("/containers/json?all=1")
        except Fout:
            with _lock:
                _latest.update(containers=[], docker=False)
            return []
        rows = [_measure_container(item) for item in listing]
        rows.sort(key=lambda r: r["name"])
        with _lock:
            alive = {item["Id"] for item in listing}
            for gone in [i for i in _counters if i not in alive]:
                del _counters[gone]
            _latest.update(containers=rows, docker=True)
        return rows


def _measure_container(item):
    row = container_row(item)
    if row["state"] not in ("running", "restarting"):
        _counters.pop(item["Id"], None)
        return row
    try:
        row["restarts"] = run.api(f"/containers/{item['Id']}/json").get("RestartCount", 0)
        new = container_usage(run.api(f"/containers/{item['Id']}/stats?stream=false&one-shot=true"))
    except Fout:
        return row  # net gestopt of verwijderd
    now = time.monotonic()
    last, old = _counters.get(item["Id"], (None, None))
    _counters[item["Id"]] = (now, new)
    row["mem"] = new["mem"]
    if not old:
        return row
    span = max(now - last, 0.001)
    row["cpu"] = round(max(0.0, 100 * (new["cpu"] - old["cpu"]) / (span * 1e9 * (os.cpu_count() or 1))), 2)
    for key in ("rx", "tx", "read", "write"):
        row[key] = max(0.0, (new[key] - old[key]) / span)
    row["net"] = row["rx"] + row["tx"]
    repeat = max(1, min(6, round(span / TICK)))  # een meting telt voor alle stappen sinds de vorige
    for key in ("cpu", "mem", "rx", "tx", "read", "write"):
        record(f"ct.{row['name']}.{key}", row[key], repeat)
    return row


def prune():
    with _lock:
        for key in [k for k, s in _series.items() if s.seen < time.time() - KEEP]:
            del _series[key]


def warn(message):
    """Een fout in de meting hoort in het logboek, maar niet elke 5 seconden."""
    if time.time() - _errors.get(message, 0) > 3600:
        _errors[message] = time.time()
        log.error("fout", f"Monitor: {message}")


def _host_loop():
    count = 0
    while True:
        started = time.monotonic()
        try:
            sample()
            count += 1
            if count % 720 == 0:
                prune()
        except Exception as error:
            warn(repr(error))
        time.sleep(max(0.5, TICK - (time.monotonic() - started)))


def _container_loop():
    pause = 1.0  # snel een tweede meting, want snelheden zijn verschillen
    while True:
        started = time.monotonic()
        try:
            sample_containers()
        except Exception as error:
            warn(repr(error))
        time.sleep(max(1.0, pause - (time.monotonic() - started)))
        pause = CONTAINER_EVERY


def start():
    """Start de metingen. Mag vaker aangeroepen worden."""
    with _lock:
        if any(t.is_alive() for t in _threads):
            return
        _threads[:] = [threading.Thread(target=target, daemon=True) for target in (_host_loop, _container_loop)]
        for thread in _threads:
            thread.start()


def ensure():
    """Zorg dat er cijfers zijn, ook de allereerste keer."""
    start()
    if "cpu" not in _latest:
        with _measuring:
            _sample()
            time.sleep(0.4)
            _sample()
    if "containers" not in _latest:
        sample_containers()


# --- Wat de pagina's nodig hebben ---

def snapshot():
    ensure()
    with _lock:
        data = dict(_latest)
        data["spark"] = {key: list(_series[key].rings[0]) for key in SPARK if key in _series}
    return data


def brief():
    """De kerncijfers voor het dashboard, met het verloop van de laatste minuten."""
    data = snapshot()
    cpu, mem, net = data["cpu"], data["mem"], data["net"]
    return {"cpu": cpu["total"], "threads": cpu["count"], "load": cpu["load"][0], "mem_total": mem["total"], "mem_used": mem["used"],
            "mem": mem["percent"], "down": net["down"], "up": net["up"], "uptime": data["uptime"], "address": info()["address"],
            "spark": {key: data["spark"].get(key, []) for key in ("cpu", "mem.pct", "net.down", "net.up")}}


def history(prefixes):
    ensure()
    wanted = [p for p in prefixes.split(",") if p]
    with _lock:
        keys = [k for k in sorted(_series) if any(k.startswith(p) for p in wanted)][:800]
        series = {k: {name: list(_series[k].rings[i]) for i, (name, _, _n) in enumerate(RANGES)} for k in keys}
    return {"ranges": {name: {"step": per * TICK, "points": points} for name, per, points in RANGES}, "series": series}


def average(key, points):
    with _lock:
        values = list(_series[key].rings[0])[-points:] if key in _series else []
    return sum(values) / len(values) if len(values) >= points else None


def findings():
    """Wat nu aandacht vraagt volgens de metingen zelf."""
    found = []
    with _lock:
        data = dict(_latest)
    top = data.get("cpu", {}).get("temp")
    if top is not None and top >= LIMITS["cpu"]:
        found.append({"tekst": f"De processor is heet ({top:.0f} °C)", "link": "#/monitor/temp"})
    for gpu in data.get("gpus", []):
        if gpu["temp"] is not None and gpu["temp"] >= LIMITS["gpu"]:
            found.append({"tekst": f"De GPU is heet ({gpu['temp']:.0f} °C)", "link": "#/monitor/gpu"})
    for sensor in data.get("temps", []):
        if sensor["chip"] == "nvme" and sensor["label"] == "Composite" and sensor["value"] >= LIMITS["nvme"]:
            found.append({"tekst": f"Een NVMe-schijf is heet ({sensor['value']:.0f} °C)", "link": "#/monitor/temp"})
    load = average("cpu", 60)
    if load is not None and load >= 95:
        found.append({"tekst": "De processor staat al minuten op volle kracht", "link": "#/monitor/cpu"})
    wait = average("cpu.iowait", 60)
    if wait is not None and wait >= 50:
        found.append({"tekst": f"De processor wacht al minuten op schijven ({wait:.0f}% iowait)", "link": "#/monitor/schijf"})
    mem = average("mem.pct", 12)
    if mem is not None and mem >= 95:
        found.append({"tekst": f"Het geheugen is bijna vol ({mem:.0f}%)", "link": "#/monitor/mem"})
    for item in data.get("containers") or []:
        if item["state"] == "restarting":
            found.append({"tekst": f"{item['name']} herstart steeds", "herstart": item["project"], "link": f"#/monitor/container/{item['name']}"})
        elif item["health"] == "niet gezond":
            found.append({"tekst": f"{item['name']} is niet gezond", "link": f"#/monitor/container/{item['name']}"})
    return found


JUNK = ("to be filled", "default string", "system product name", "system manufacturer", "not specified", "o.e.m.", "none")


def dmi(name):
    text = sensors.read(f"{sensors.SYS}/class/dmi/id/{name}").strip()
    return "" if not text or any(j in text.lower() for j in JUNK) else text


def hardware():
    """Moederbord en BIOS uit de firmware van de server. Leeg als de server die niet deelt."""
    board = " ".join(x for x in (dmi("board_vendor"), dmi("board_name")) if x)
    product = " ".join(x for x in (dmi("sys_vendor"), dmi("product_name")) if x)
    bios = " · ".join(x for x in (dmi("bios_version"), dmi("bios_date")) if x)
    return {"board": board, "product": product if product != board else "", "bios": bios}


def info():
    """Vaste gegevens over de server. Verandert zelden, dus even bewaard."""
    if _cache.get("info", (0,))[0] > time.time() - 300:
        return _cache["info"][1]
    release = dict(line.split("=", 1) for line in sensors.read("/etc/os-release").splitlines() if "=" in line)
    model = ""
    for line in sensors.read(f"{sensors.PROC}/cpuinfo").splitlines():
        if line.split(":")[0].strip() in ("model name", "Model", "Hardware") and ":" in line:
            model = line.split(":", 1)[1].strip()
            break
    boot = time.time() - (sensors.number(sensors.read(f"{sensors.PROC}/uptime").split(" ")[0].split(".")[0]) or 0)
    try:
        docker = run.api("/version").get("Version", "")
    except Fout:
        docker = ""
    uname = os.uname()
    data = {"host": socket.gethostname(), "system": release.get("PRETTY_NAME", "").strip('"'), "kernel": uname.release, "arch": uname.machine,
            "cpu": model, "cpus": os.cpu_count() or 1, "mem": sensors.memory(sensors.parse_meminfo(sensors.read(f"{sensors.PROC}/meminfo")))["total"],
            "boot": boot, "docker": docker, "version": paths.version(), "address": metrics.address(), **sensors.hardware()}
    _cache["info"] = (time.time(), data)
    return data
