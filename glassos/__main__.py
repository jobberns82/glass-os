"""Start van glassOS."""
import os
import threading
import time
from .apps import actions, appdata, store as apps, updates
from .core import jobs, log, paths
from .disks import sleep
from .system import monitor, push, selfupdate
from .web import server


_waiting = set()  # apps waarvan de appdata-schijf weg is
_reported = {}    # laatste fout per taak, zodat dezelfde fout niet elke ronde in het logboek komt


def start_waiting():
    """Start apps zodra hun appdata-schijf terug is."""
    for name in apps.names():
        meta = apps.meta(name)
        if not appdata.available(meta):
            _waiting.add(name)
        elif name in _waiting and not jobs.busy(f"app:{name}"):
            if meta.get("actief", True):
                actions.action(name, "start")
            _waiting.discard(name)  # pas na het starten: lukt dat niet, dan volgt een nieuwe poging


def round_trip(tasks):
    """Eén ronde van de bewaking. Een taak die mislukt houdt de andere niet tegen."""
    for task in tasks:
        name = f"{task.__module__}.{task.__name__}"
        try:
            task()
            _reported.pop(name, None)
        except Exception as error:
            if _reported.get(name) != repr(error):
                _reported[name] = repr(error)
                log.error("fout", f"Bewaking ({name}): {error!r}")


def watch():
    while True:
        time.sleep(20)
        round_trip((start_waiting, sleep.keep, push.tick, updates.tick, selfupdate.verify))


def main():
    if paths.DEV:
        from .core import devmode
        devmode.activate()
    for folder in (paths.etc(), paths.apps(), paths.packages()):
        folder.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("GLASSOS_PORT", "8090"))
    httpd = server.create(port)
    log.add("glassOS", f"glassOS {paths.version()} gestart")
    selfupdate.verify()
    threading.Thread(target=watch, daemon=True).start()
    monitor.start()
    httpd.serve_forever()


if __name__ == "__main__":
    main()
