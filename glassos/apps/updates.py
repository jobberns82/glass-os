"""Nieuwe images alvast ophalen en vergelijken met wat er draait."""
from . import actions, appdata, store
from ..core import jobs, log, run


def outdated(name):
    for container in actions.containers().get(name, []):
        # Na het ophalen toont 'docker ps' bij een oude container het image-ID in plaats van de naam,
        # dus de naam komt uit de container zelf.
        current = run.run(["docker", "inspect", "-f", "{{.Config.Image}} {{.Image}}", container["name"]], timeout=30)
        if not current.ok or len(current.out.split()) != 2:
            continue
        image, running = current.out.split()
        latest = run.run(["docker", "image", "inspect", "-f", "{{.Id}}", image], timeout=30)
        if latest.ok and running != latest.out.strip():
            return True
    return False


def check(job=None):
    for name in store.names():
        if jobs.busy(f"app:{name}"):
            continue
        result = run.run(actions.command(name, "pull", "-q", "--ignore-buildable"),
                         env=actions.env(name), timeout=1800)
        if not result.ok:
            log.error("app", f"{name}: controleren op updates mislukt")
            continue
        found = outdated(name)
        store.set_meta(name, update=found)
        if job:
            job.line(f"{name}: {'update beschikbaar' if found else 'actueel'}")
        if found and store.meta(name).get("auto") and store.meta(name).get("actief", True) and appdata.available(store.meta(name)):
            actions.action(name, "update")
