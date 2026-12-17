"""Nieuwe images alvast ophalen en vergelijken met wat er draait."""
from . import actions, appdata, store
from ..core import jobs, log, run


def outdated(name):
    for container in actions.containers().get(name, []):
        current = run.run(["docker", "inspect", "-f", "{{.Image}}", container["name"]], timeout=30)
        latest = run.run(["docker", "image", "inspect", "-f", "{{.Id}}", container["image"]], timeout=30)
        if current.ok and latest.ok and current.out.strip() != latest.out.strip():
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
