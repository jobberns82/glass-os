"""SMART via smartmontools."""
import json
import shutil
import time
from ..core import paths, run, validate

_cache = {}


def installed():
    return paths.DEV or bool(shutil.which("smartctl"))


def read(device, max_age=3600):
    validate.check("apparaat", device)
    stamp, value = _cache.get(device, (0, None))
    if value and time.time() - stamp < max_age:
        return value
    if not installed():
        return {"beschikbaar": False}
    # -n standby: een slapende schijf wordt niet wakker gemaakt
    result = run.run(["smartctl", "-n", "standby", "-j", "-a", device], timeout=60)
    try:
        data = json.loads(result.out)
    except ValueError:
        return {"beschikbaar": True, "ondersteund": False}
    notes = " ".join(m.get("string", "") for m in (data.get("smartctl") or {}).get("messages") or []).upper()
    if "STANDBY" in notes or "SLEEP" in notes:
        return value or {"beschikbaar": True, "ondersteund": False, "slaapt": True}
    status = data.get("smart_status") or {}
    if "passed" not in status:
        value = {"beschikbaar": True, "ondersteund": False}
    else:
        rows = data.get("ata_smart_attributes", {}).get("table", [])
        attributes = [{"naam": r["name"].replace("_", " "), "waarde": str(r.get("raw", {}).get("string", ""))}
                      for r in rows]
        attributes += [{"naam": k.replace("_", " "), "waarde": str(v)}
                       for k, v in (data.get("nvme_smart_health_information_log") or {}).items()]
        bad = {r["id"]: r.get("raw", {}).get("value", 0) for r in rows if r.get("id") in (5, 197, 198)}
        value = {"beschikbaar": True, "ondersteund": True,
                 "goed": status["passed"] and not any(bad.values()),
                 "temperatuur": data.get("temperature", {}).get("current"),
                 "uren": data.get("power_on_time", {}).get("hours"), "kenmerken": attributes}
    _cache[device] = (time.time(), value)
    return value
