"""Nieuwe images alvast ophalen en vergelijken met wat er draait."""
from concurrent.futures import ThreadPoolExecutor

from . import actions, appdata, store
from ..core import jobs, log, run
from ..core.errors import Fout


PARALLEL = 4
LABEL = '{{.Id}} {{index .Config.Labels "org.opencontainers.image.version"}}'


def _image(ref):
    """Id en versielabel van een image; de versie is leeg als de maker geen label zet."""
    result = run.run(["docker", "image", "inspect", "-f", LABEL, ref], timeout=30)
    parts = result.out.split() if result.ok else []
    return (parts[0], parts[1] if len(parts) > 1 and parts[1] != "<no" else "") if parts else ("", "")


def outdated(name):
    """Geeft (versie nu, versie nieuw) als er een update is, anders None."""
    for container in actions.containers().get(name, []):
        # Na het ophalen toont 'docker ps' bij een oude container het image-ID in plaats van de naam,
        # dus de naam komt uit de container zelf.
        current = run.run(["docker", "inspect", "-f", "{{.Config.Image}} {{.Image}}", container["name"]], timeout=30)
        if not current.ok or len(current.out.split()) != 2:
            continue
        image, running = current.out.split()
        latest, new_version = _image(image)
        if latest and running != latest:
            return _image(running)[1], new_version
    return None


def _check_one(name, job):
    if jobs.busy(f"app:{name}"):
        return
    result = run.run(actions.command(name, "pull", "-q", "--ignore-buildable"),
                     env=actions.env(name), timeout=1800)
    if not result.ok:
        log.error("app", f"{name}: controleren op updates mislukt")
        return
    found = outdated(name)
    store.set_meta(name, update=bool(found), versie=list(found) if found else [])
    if job:
        job.line(f"{name}: {'update beschikbaar' if found else 'actueel'}")
    if found and store.meta(name).get("auto") and store.meta(name).get("actief", True) and appdata.available(store.meta(name)):
        try:
            actions.action(name, "update")
        except Fout as error:  # bijvoorbeeld net een andere taak bezig; de volgende ronde opnieuw
            log.error("app", f"{name}: automatisch bijwerken niet gestart ({error})")


def _safe(name, job):
    try:
        _check_one(name, job)
    except Exception as error:  # één app die faalt mag de controle van de rest niet afbreken
        log.error("app", f"{name}: controleren op updates mislukt ({error!r})")


def check(job=None):
    """Alle apps tegelijk (maximaal PARALLEL), zodat een update meteen verschijnt in plaats van na de rij ervoor."""
    with ThreadPoolExecutor(PARALLEL) as pool:
        list(pool.map(lambda name: _safe(name, job), store.names()))
