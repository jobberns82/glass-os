"""Taakbeheer: processen tonen en beëindigen. Leest alleen iets als de pagina open is."""
import glob
import os
import pwd
import signal
import threading
import time
from . import sensors
from ..core import log
from ..core.errors import Fout

STALE = 30      # na zoveel seconden zegt de vorige meting niets meer over nu
SHORTEST = 2    # vaker meten geeft onrustige cijfers
_lock = threading.Lock()
_last = {}
_users = {}


def parse_process(text):
    """(naam, begintijd, processortijd) uit /proc/<pid>/stat."""
    left, _, right = text.rpartition(")")
    fields = right.split()
    return left.partition("(")[2], int(fields[19]), int(fields[11]) + int(fields[12])


def user_name(uid):
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]


def scan():
    page, found = os.sysconf("SC_PAGE_SIZE"), {}
    for folder in glob.glob(f"{sensors.PROC}/[0-9]*"):
        pid = int(folder.rsplit("/", 1)[1])
        try:
            comm, start, ticks = parse_process(sensors.read(f"{folder}/stat"))
            statm = sensors.read(f"{folder}/statm").split()
            args = sensors.read(f"{folder}/cmdline").replace("\0", " ").strip()
            uid = os.stat(folder).st_uid
        except (ValueError, IndexError, OSError):
            continue  # het proces is net gestopt
        if not args:
            continue  # kernelthreads en zombies: geen programma om te beheren
        base = os.path.basename(args.split(" ")[0])
        found[pid] = {"pid": pid, "uid": uid, "name": base if base.startswith(comm) else comm, "user": user_name(uid), "cmd": args[:300],
                      "start": start, "ticks": ticks, "mem": int(statm[1]) * page if len(statm) > 1 else 0}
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
        result.append({k: item[k] for k in ("pid", "name", "user", "cmd", "start", "mem")}
                      | {"cpu": round(share, 1), "system": item["uid"] < 1000 or item["uid"] == 65534})
    result.sort(key=lambda p: (-p["cpu"], -p["mem"]))
    return result


def listing():
    """Alle processen. Het verbruik gaat over de tijd sinds de vorige keer; de eerste keer is dat een halve seconde."""
    with _lock:
        now = time.monotonic()
        if now - _last.get("time", -STALE) >= STALE:
            _last.update(time=now, scan=scan())
            time.sleep(0.5)
        elif now - _last["time"] < SHORTEST and "result" in _last:
            return _last["result"]
        now, found = time.monotonic(), scan()
        _last["result"] = with_cpu(_last["scan"], found, now - _last["time"], os.cpu_count() or 1)
        _last.update(time=now, scan=found)
        return _last["result"]


def start_of(pid):
    try:
        return parse_process(sensors.read(f"{sensors.PROC}/{int(pid)}/stat"))[1]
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
    name = parse_process(sensors.read(f"{sensors.PROC}/{pid}/stat"))[0]
    try:
        os.kill(pid, signal.SIGKILL if hard else signal.SIGTERM)
    except ProcessLookupError:
        raise Fout("Het proces is al gestopt") from None
    except PermissionError:
        raise Fout("Geen rechten om dit proces te beëindigen") from None
    log.add("proces", f"Proces {name} ({pid}) {'geforceerd gestopt' if hard else 'gevraagd te stoppen'}")
