"""Start van glassOS."""
import os
import threading
import time
from .apps import actions, appdata, share, store as apps, updates
from .core import jobs, log, paths
from .disks import sleep
from .system import monitor, push
from .web import server

CHECK_EVERY = 12 * 3600


def share_apps():
    try:
        share.write()
    except Exception as error:
        log.error("fout", f"Lijst voor Hub: {error!r}")


def watch():
    """Start apps zodra de appdata-schijf terug is en zoek app-updates."""
    waiting, last_check = set(), 0
    while True:
        time.sleep(20)
        share_apps()
        try:
            for name in apps.names():
                meta = apps.meta(name)
                if not appdata.available(meta):
                    waiting.add(name)
                elif name in waiting and not jobs.busy(f"app:{name}"):
                    if meta.get("actief", True):
                        actions.action(name, "start")
                    waiting.discard(name)  # pas na het starten: lukt dat niet, dan volgt een nieuwe poging
            sleep.keep()
            push.tick()
            if time.time() - last_check > CHECK_EVERY and not jobs.busy("app-updates"):
                last_check = time.time()
                jobs.start("app-updates", "Apps controleren op updates", updates.check)
        except Exception as error:
            log.error("fout", f"Bewaking: {error!r}")


def main():
    if paths.DEV:
        from .core import devmode
        devmode.activate()
    for folder in (paths.etc(), paths.apps(), paths.packages()):
        folder.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("GLASSOS_PORT", "8090"))
    httpd = server.create(port)
    log.add("glassOS", f"glassOS {paths.version()} gestart")
    share_apps()
    threading.Thread(target=watch, daemon=True).start()
    monitor.start()
    httpd.serve_forever()


if __name__ == "__main__":
    main()
