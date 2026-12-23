"""Uitlezen van de server: processor, geheugen, netwerk, schijven, sensoren en GPU uit /proc en /sys.

Alleen lezen, zonder iets te onthouden, zodat het zonder echte server te testen is.
"""
import glob
import re
import shutil
from ..core import run

PROC, SYS = "/proc", "/sys"
SKIP_NET = ("veth", "br-", "docker", "virbr", "tap", "vnet", "tun", "cni", "flannel", "cali")
DISK = re.compile(r"^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)$")
CPU_CHIPS = ("k10temp", "coretemp", "zenpower", "cpu_thermal", "cpu-thermal")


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


# Wat fabrikanten invullen als ze niets invullen.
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
