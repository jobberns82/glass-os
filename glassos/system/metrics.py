"""Live metingen uit /proc, plus verbruik per container."""
import json
import os
import time
from ..core import run

_previous = {}


def _cpu():
    with open("/proc/stat") as handle:
        values = [int(v) for v in handle.readline().split()[1:]]
    return sum(values), values[3] + values[4]


def _network():
    received = sent = 0
    with open("/proc/net/dev") as handle:
        for line in handle.readlines()[2:]:
            name, data = line.split(":", 1)
            if name.strip().startswith(("lo", "veth", "br-", "docker", "virbr")):
                continue
            fields = data.split()
            received, sent = received + int(fields[0]), sent + int(fields[8])
    return received, sent


def live():
    total, idle = _cpu()
    received, sent = _network()
    now = time.monotonic()
    old = _previous.get("live")
    _previous["live"] = (now, total, idle, received, sent)
    cpu = down = up = 0
    if old:
        span = max(now - old[0], 0.001)
        if total > old[1]:
            cpu = 100 * (1 - (idle - old[2]) / (total - old[1]))
        down, up = (received - old[3]) / span, (sent - old[4]) / span
    memory = {}
    with open("/proc/meminfo") as handle:
        for line in handle:
            key, value = line.split(":")
            memory[key] = int(value.split()[0]) * 1024
    with open("/proc/uptime") as handle:
        uptime = float(handle.read().split()[0])
    return {"cpu": round(max(0, min(cpu, 100)), 1), "cores": os.cpu_count(), "load": os.getloadavg()[0],
            "mem_total": memory["MemTotal"], "mem_used": memory["MemTotal"] - memory["MemAvailable"],
            "down": max(0, down), "up": max(0, up), "uptime": uptime, "address": address()}


def address():
    result = run.run(["hostname", "-I"], timeout=5)
    return result.out.split()[0] if result.ok and result.out.split() else ""


def storage(mounts):
    result = []
    for label, path in mounts:
        try:
            stats = os.statvfs(path)
        except OSError:
            continue
        total = stats.f_blocks * stats.f_frsize
        free = stats.f_bavail * stats.f_frsize
        used = total - stats.f_bfree * stats.f_frsize
        if total:
            result.append({"name": label, "total": total, "used": used,
                           "percent": round(100 * used / (used + free), 1) if used + free else 0})
    return result


_UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12,
          "kib": 1024, "mib": 1024**2, "gib": 1024**3, "tib": 1024**4}


def size(text):
    text = text.strip().lower()
    number = text.rstrip("kmgtib")
    try:
        return float(number) * _UNITS.get(text[len(number):], 1)
    except ValueError:
        return 0


def containers(projects):
    """Verbruik per app en container, met netwerksnelheid."""
    result = run.run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=30)
    stats = {}
    for line in result.out.splitlines() if result.ok else []:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        stats[item["Name"]] = item
    now = time.monotonic()
    apps = []
    for project, members in projects.items():
        rows = []
        for container in members:
            item = stats.get(container["name"])
            if not item:
                continue
            network = sum(size(x) for x in item.get("NetIO", "0B / 0B").split("/"))
            old = _previous.get(container["name"])
            _previous[container["name"]] = (now, network)
            rows.append({"name": container["name"], "service": container["service"],
                         "cpu": float(item.get("CPUPerc", "0%").rstrip("%") or 0),
                         "mem": size(item.get("MemUsage", "0B").split("/")[0]),
                         "net": max(0, (network - old[1]) / max(now - old[0], 0.001)) if old else 0})
        if rows:
            apps.append({"name": project, "containers": rows,
                         **{key: sum(r[key] for r in rows) for key in ("cpu", "mem", "net")}})
    return apps
