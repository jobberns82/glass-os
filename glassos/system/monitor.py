"""Monitor: live cijfers met korte geschiedenis.

Processor (ook per kern), geheugen, netwerk, schijfsnelheid, temperaturen, GPU,
containers en processen. Alles komt uit /proc, /sys en de Docker-socket en wordt alleen gelezen.
Een achtergrondtaak meet elke 5 seconden en bewaart gemiddelden voor 5 minuten, 1 uur en 24 uur.
Schijven worden hier nooit uitgelezen via SMART, zodat een slapende schijf niet wakker wordt.
"""
import glob
import os
import pwd
import re
import shutil
import signal
import socket
import threading
import time
from collections import deque
from . import metrics
from ..core import log, paths, run
from ..core.errors import Fout

PROC, SYS = "/proc", "/sys"
TICK = 5                   # seconden tussen twee metingen van het systeem
CONTAINER_EVERY = 10       # seconden tussen twee metingen van de containers
# (naam, metingen per punt, aantal punten): 5 min per 5 s, 1 uur per 30 s, 24 uur per 5 min
RANGES = (("5m", 1, 60), ("1u", 6, 120), ("24u", 60, 288))
KEEP = 24 * 3600
SKIP_NET = ("veth", "br-", "docker", "virbr", "tap", "vnet", "tun", "cni", "flannel", "cali")
DISK = re.compile(r"^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)$")
CPU_CHIPS = ("k10temp", "coretemp", "zenpower", "cpu_thermal", "cpu-thermal")
LIMITS = {"cpu": 90, "gpu": 95, "nvme": 75}   # graden waarboven aandacht nodig is
SPARK = ("cpu", "mem.pct", "net.down", "net.up", "disk.read", "disk.write", "cpu.temp", "gpu.0.busy")

_lock = threading.RLock()
_containers_lock = threading.Lock()
_measuring = threading.Lock()   # twee metingen tegelijk geven verkeerde snelheden
_series = {}
_prev = {}
_counters = {}               # container-id -> (tijd, tellers) van de vorige meting
_latest = {}
_processes = []
_threads = []
_errors = {}
_users = {}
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


def read(path):
    try:
        with open(path) as handle:
            return handle.read()
    except OSError:
        return ""


def number(text, scale=1):
    try:
        return int(text.strip()) / scale
    except ValueError:
        return None


# --- Lezen en omrekenen (zonder bijwerkingen, zodat het zonder echte server te testen is) ---

def parse_stat(text):
    result = {}
    for line in text.splitlines():
        if not line.startswith("cpu"):
            continue
        name, *fields = line.split()
        v = ([int(x) for x in fields[:8]] + [0] * 8)[:8]
        result[name] = {"total": sum(v), "idle": v[3] + v[4], "iowait": v[4], "user": v[0] + v[1], "system": v[2] + v[5] + v[6]}
    return result


def usage(old, new):
    span = new["total"] - old["total"]
    if span <= 0:
        return {"total": 0.0, "user": 0.0, "system": 0.0, "iowait": 0.0}

    def share(value):
        return round(max(0.0, min(100.0, 100 * value / span)), 1)
    return {"total": share(span - (new["idle"] - old["idle"])), "user": share(new["user"] - old["user"]),
            "system": share(new["system"] - old["system"]), "iowait": share(new["iowait"] - old["iowait"])}


def parse_meminfo(text):
    info = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        parts = value.split()
        if parts and parts[0].isdigit():
            info[key] = int(parts[0]) * (1024 if len(parts) > 1 else 1)
    return info


def memory(info):
    total = info.get("MemTotal", 0)
    available = info.get("MemAvailable", info.get("MemFree", 0))
    swap = info.get("SwapTotal", 0)
    return {"total": total, "used": total - available, "available": available,
            "percent": round(100 * (total - available) / total, 1) if total else 0.0,
            "cached": info.get("Cached", 0) + info.get("SReclaimable", 0), "buffers": info.get("Buffers", 0),
            "swap_total": swap, "swap_used": swap - info.get("SwapFree", 0)}


def parse_net(text):
    result = {}
    for line in text.splitlines()[2:]:
        name, _, data = line.partition(":")
        name = name.strip()
        fields = data.split()
        if not name or name == "lo" or name.startswith(SKIP_NET) or len(fields) < 9:
            continue
        result[name] = {"rx": int(fields[0]), "tx": int(fields[8])}
    return result


def parse_disks(text):
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 13 and DISK.match(fields[2]):
            result[fields[2]] = {"read": int(fields[5]) * 512, "write": int(fields[9]) * 512, "ms": int(fields[12])}
    return result


def hwmon():
    """Temperaturen en ventilatoren van alle sensoren. De sensor van een schijf (drivetemp) slaan we over."""
    found = []
    for folder in glob.glob(f"{SYS}/class/hwmon/hwmon*"):
        chip = read(f"{folder}/name").strip()
        if chip and chip != "drivetemp":
            found.append((int(re.sub(r"\D", "", folder.rsplit("/", 1)[1]) or 0), folder, chip))
    found.sort()
    names = [chip for _, _, chip in found]
    temps, fans = [], []
    for num, folder, chip in found:
        name = f"{chip}{num}" if names.count(chip) > 1 else chip
        for path in sorted(glob.glob(f"{folder}/temp*_input")):
            n = re.search(r"temp(\d+)_input", path)[1]
            value = number(read(path), 1000)
            if value is None:
                continue
            label = read(f"{folder}/temp{n}_label").strip() or f"temp{n}"
            temps.append({"key": f"temp.{name}.{label}", "chip": chip, "label": label, "value": value,
                          "crit": number(read(f"{folder}/temp{n}_crit"), 1000)})
        for path in sorted(glob.glob(f"{folder}/fan*_input")):
            n = re.search(r"fan(\d+)_input", path)[1]
            value = number(read(path))
            if value is not None:
                fans.append({"key": f"fan.{name}.{n}", "chip": chip, "label": read(f"{folder}/fan{n}_label").strip() or f"Ventilator {n}", "value": value})
    return temps, fans


def cpu_temp(temps):
    chips = [t for t in temps if t["chip"] in CPU_CHIPS]
    for wanted in ("Tctl", "Tdie", "Package id 0"):
        for sensor in chips:
            if sensor["label"] == wanted:
                return sensor["value"]
    return max((t["value"] for t in chips), default=None)


def frequency():
    values = [number(read(path)) for path in glob.glob(f"{SYS}/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
    values = [v for v in values if v]
    return round(sum(values) / len(values) / 1000) if values else None


def gpus():
    """AMD via sysfs, NVIDIA via nvidia-smi. Andere merken tonen we niet."""
    found = []
    for path in sorted(glob.glob(f"{SYS}/class/drm/card*")):
        device = f"{path}/device"
        if not re.fullmatch(r"card\d+", path.rsplit("/", 1)[1]) or read(f"{device}/vendor").strip() != "0x1002":
            continue
        busy = number(read(f"{device}/gpu_busy_percent"))
        if busy is None:
            continue
        sensors = glob.glob(f"{device}/hwmon/hwmon*")
        sensor = sensors[0] if sensors else ""
        power = number(read(f"{sensor}/power1_average") or read(f"{sensor}/power1_input"), 1e6) if sensor else None
        clock = number(read(f"{sensor}/freq1_input"), 1e6) if sensor else None
        found.append({"name": "AMD", "busy": busy, "vram_used": number(read(f"{device}/mem_info_vram_used")),
                      "vram_total": number(read(f"{device}/mem_info_vram_total")),
                      "temp": number(read(f"{sensor}/temp1_input"), 1000) if sensor else None,
                      "power": round(power, 1) if power is not None else None, "clock": round(clock) if clock else None})
    if shutil.which("nvidia-smi"):
        query = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr"
        result = run.run(["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"], timeout=10)
        for line in result.out.splitlines() if result.ok else []:
            part = [x.strip() for x in line.split(",")]
            if len(part) < 7:
                continue

            def value(text, scale=1):
                try:
                    return float(text) * scale
                except ValueError:
                    return None
            found.append({"name": part[0], "busy": value(part[1]), "vram_used": value(part[2], 1024 ** 2),
                          "vram_total": value(part[3], 1024 ** 2), "temp": value(part[4]), "power": value(part[5]), "clock": value(part[6])})
    for i, gpu in enumerate(found):
        gpu["index"] = i
    return found


def parse_process(text):
    """(naam, aantal threads, begintijd, processortijd) uit /proc/<pid>/stat."""
    left, _, right = text.rpartition(")")
    fields = right.split()
    return left.partition("(")[2], int(fields[17]), int(fields[19]), int(fields[11]) + int(fields[12])


def user_name(uid):
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]


def read_processes():
    page, found = os.sysconf("SC_PAGE_SIZE"), {}
    for folder in glob.glob(f"{PROC}/[0-9]*"):
        pid = int(folder.rsplit("/", 1)[1])
        try:
            comm, threads, start, ticks = parse_process(read(f"{folder}/stat"))
            statm = read(f"{folder}/statm").split()
            args = read(f"{folder}/cmdline").replace("\0", " ").strip()
            uid = os.stat(folder).st_uid
        except (ValueError, IndexError, OSError):
            continue  # het proces is net gestopt
        if not args:
            continue  # kernelthreads en zombies: geen programma om te beheren
        base = os.path.basename(args.split(" ")[0])
        found[pid] = {"pid": pid, "uid": uid, "name": base if base.startswith(comm) else comm, "user": user_name(uid), "cmd": args[:300],
                      "threads": threads, "start": start, "ticks": ticks, "mem": int(statm[1]) * page if len(statm) > 1 else 0}
    return found


def with_cpu(old, new, span, cpus):
    """Processortijd van de laatste periode als deel van de hele processor."""
    clock = os.sysconf("SC_CLK_TCK")
    result = []
    for pid, item in new.items():
        before = old.get(pid)
        share = 0.0
        if before and before["start"] == item["start"] and span > 0:
            share = max(0.0, 100 * (item["ticks"] - before["ticks"]) / (clock * span * cpus))
        result.append({k: item[k] for k in ("pid", "name", "user", "cmd", "threads", "start", "mem")}
                      | {"cpu": round(share, 1), "system": item["uid"] < 1000 or item["uid"] == 65534})
    result.sort(key=lambda p: (-p["cpu"], -p["mem"]))
    return result


# --- Meten ---

def sample():
    """Eén meting van het systeem en de processen."""
    with _measuring:
        _sample()


def _sample():
    now = time.monotonic()
    cpus = os.cpu_count() or 1
    stat = parse_stat(read(f"{PROC}/stat"))
    mem = memory(parse_meminfo(read(f"{PROC}/meminfo")))
    nets, disks = parse_net(read(f"{PROC}/net/dev")), parse_disks(read(f"{PROC}/diskstats"))
    temps, fans = hwmon()
    gpu_list = gpus()
    procs = read_processes()
    with _lock:
        old = _prev.get("host")
        _prev["host"] = {"time": now, "stat": stat, "nets": nets, "disks": disks, "procs": procs}
    uptime = number(read(f"{PROC}/uptime").split(" ")[0].split(".")[0]) or 0
    cores = sorted((k for k in stat if k != "cpu"), key=lambda k: int(k[3:]))
    cpu_now = {"total": 0.0, "user": 0.0, "system": 0.0, "iowait": 0.0}
    core_usage, down, up, interfaces, devices, read_rate, write_rate = [], 0.0, 0.0, [], [], 0.0, 0.0
    if old:
        span = max(now - old["time"], 0.001)
        if "cpu" in stat and "cpu" in old["stat"]:
            cpu_now = usage(old["stat"]["cpu"], stat["cpu"])
        core_usage = [usage(old["stat"][k], stat[k])["total"] if k in old["stat"] else 0.0 for k in cores]
        for name, item in nets.items():
            before = old["nets"].get(name)
            rx = max(0.0, (item["rx"] - before["rx"]) / span) if before else 0.0
            tx = max(0.0, (item["tx"] - before["tx"]) / span) if before else 0.0
            speed = number(read(f"{SYS}/class/net/{name}/speed"))
            interfaces.append({"name": name, "down": rx, "up": tx, "speed": speed if speed and speed > 0 else None})
            down, up = down + rx, up + tx
        for name, item in sorted(disks.items()):
            before = old["disks"].get(name)
            r = max(0.0, (item["read"] - before["read"]) / span) if before else 0.0
            w = max(0.0, (item["write"] - before["write"]) / span) if before else 0.0
            busy = min(100.0, max(0.0, 100 * (item["ms"] - before["ms"]) / (span * 1000))) if before else 0.0
            devices.append({"name": name, "read": r, "write": w, "busy": round(busy, 1)})
            read_rate, write_rate = read_rate + r, write_rate + w
        processes = with_cpu(old["procs"], procs, span, cpus)
    else:
        processes = with_cpu({}, procs, 0, cpus)
        core_usage = [0.0] * len(cores)
    load = os.getloadavg()
    cpu_value = cpu_temp(temps)
    freq = frequency()
    snapshot = {"time": time.time(), "uptime": uptime, "host": socket.gethostname(),
                "cpu": {**cpu_now, "cores": core_usage, "count": cpus, "freq": freq, "load": list(load), "temp": cpu_value},
                "mem": mem, "net": {"down": down, "up": up, "interfaces": interfaces},
                "disk": {"read": read_rate, "write": write_rate, "devices": devices},
                "temps": temps, "fans": fans, "gpus": gpu_list,
                "processes": {"count": len(procs), "threads": sum(p["threads"] for p in procs.values())}}
    with _lock:
        _latest.update(snapshot)
        _processes[:] = processes[:500]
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


def processes():
    ensure()
    with _lock:
        return list(_processes)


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
    text = read(f"{SYS}/class/dmi/id/{name}").strip()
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
    release = dict(line.split("=", 1) for line in read("/etc/os-release").splitlines() if "=" in line)
    model = ""
    for line in read(f"{PROC}/cpuinfo").splitlines():
        if line.split(":")[0].strip() in ("model name", "Model", "Hardware") and ":" in line:
            model = line.split(":", 1)[1].strip()
            break
    boot = time.time() - (number(read(f"{PROC}/uptime").split(" ")[0].split(".")[0]) or 0)
    try:
        docker = run.api("/version").get("Version", "")
    except Fout:
        docker = ""
    uname = os.uname()
    data = {"host": socket.gethostname(), "system": release.get("PRETTY_NAME", "").strip('"'), "kernel": uname.release, "arch": uname.machine,
            "cpu": model, "cpus": os.cpu_count() or 1, "mem": memory(parse_meminfo(read(f"{PROC}/meminfo")))["total"],
            "boot": boot, "docker": docker, "version": paths.version(), "address": metrics.address(), **hardware()}
    _cache["info"] = (time.time(), data)
    return data


# --- Processen beëindigen ---

def start_of(pid):
    try:
        return parse_process(read(f"{PROC}/{int(pid)}/stat"))[2]
    except (ValueError, IndexError):
        return None


def terminate(pid, start, hard=False):
    """Stuur een proces het signaal om te stoppen. Alleen als het nog hetzelfde proces is als in de lijst."""
    try:
        pid, start = int(pid), int(start)
    except (TypeError, ValueError):
        raise Fout("Ongeldig proces") from None
    if pid <= 1 or pid == os.getpid():
        raise Fout("Dit proces kan niet beëindigd worden")
    if start_of(pid) != start:
        raise Fout("Het proces is al gestopt")
    name = parse_process(read(f"{PROC}/{pid}/stat"))[0]
    try:
        os.kill(pid, signal.SIGKILL if hard else signal.SIGTERM)
    except ProcessLookupError:
        raise Fout("Het proces is al gestopt") from None
    except PermissionError:
        raise Fout("Geen rechten om dit proces te beëindigen") from None
    log.add("proces", f"Proces {name} ({pid}) {'geforceerd gestopt' if hard else 'gevraagd te stoppen'}")
