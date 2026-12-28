"""App-updates zoeken en uitvoeren.

Zoeken vergelijkt per container de digest van het image dat draait met wat de registry nu onder dezelfde tag heeft.
Er wordt nooit iets opgehaald of gewijzigd. Lukt vergelijken niet, dan blijft staan wat al bekend was, met de reden erbij.
Meerdere apps worden na elkaar bijgewerkt, zodat een app waar andere van afhangen (zoals de DNS-server) ze niet kan storen."""
import time
from concurrent.futures import ThreadPoolExecutor

from . import actions, appdata, registry, store
from ..core import jobs, log, run
from ..core.errors import Fout

PARALLEL = 4
FIRST_CHECK = 120        # na het opstarten, zodat netwerk en containers er zijn
CHECK_EVERY = 3600
RECENT = 600             # bij het openen van de pagina Apps alleen opnieuw zoeken als het langer geleden is
RETRY_AUTO = 24 * 3600   # dezelfde versie hooguit eens per dag opnieuw automatisch proberen
VERSION_LABEL = "org.opencontainers.image.version"

_next_check = time.monotonic() + FIRST_CHECK
_searched = None         # wanneer er voor het laatst is gezocht
_waiting = []            # apps die in de rij staan om bijgewerkt te worden


# ---------- zoeken ----------

def _running_images(name):
    """{(image-verwijzing, image-ID): versielabel} van de containers van de app. Fout als Docker niet antwoordt."""
    found = {}
    for item in run.api("/containers/json?all=1"):
        labels = item.get("Labels") or {}
        if labels.get("com.docker.compose.project") != name or labels.get("com.docker.compose.oneoff") == "True":
            continue
        # De lijst toont bij een ouder image soms het ID in plaats van de naam; de container zelf weet de naam altijd.
        container = run.api(f"/containers/{item['Id']}/json")
        labels = container["Config"].get("Labels") or {}  # een container neemt de labels van zijn image over
        found[container["Config"]["Image"], container["Image"]] = labels.get(VERSION_LABEL, "")
    return found


def _digests(image_id):
    """Digests waaronder een image in de registry staat. Leeg bij een lokaal gebouwd image."""
    try:
        image = run.api(f"/images/{image_id}/json")
    except Fout as error:
        if error.status != 404:
            raise
        # Nieuwere Docker vergeet een image zodra de tag verschuift, ook als er nog een container op draait.
        # Het ID is daar zelf de digest.
        return {image_id}
    return {d.split("@")[1] for d in image.get("RepoDigests") or [] if "@" in d}


def compare(name):
    """(update, probleem). Update is {versie, nieuw} of None; probleem is de reden als iets niet te vergelijken was."""
    versions, digests, problem = [], [], ""
    for (reference, image_id), version in _running_images(name).items():
        source = registry.parse(reference)
        if not source:
            continue  # vastgezet op een digest
        own = _digests(image_id)
        if not own:
            continue  # lokaal gebouwd: er is geen nieuwere versie om op te halen
        try:
            newest = registry.digest(*source)
        except registry.Onbereikbaar as error:
            problem = str(error)
            continue
        if newest not in own:
            digests.append(newest)
            if not versions:
                versions = [version, registry.version(source[0], source[1], newest)]
    return ({"versie": versions, "nieuw": " ".join(sorted(digests))} if digests else None), problem


def check(name):
    """Controleer één app en bewaar de uitslag."""
    key = f"app:{name}"
    before = jobs.get(key)
    if jobs.busy(key):
        return
    try:
        found, problem = compare(name)
    except Fout as error:
        found, problem = None, str(error)
    except Exception as error:  # een onverwacht antwoord mag de controle van de andere apps niet afbreken
        found, problem = None, "onverwacht antwoord"
        log.error("app", f"{name}: controleren op updates mislukt ({error!r})")
    if jobs.get(key) is not before:
        return  # intussen gewijzigd of bijgewerkt: deze uitslag klopt niet meer
    if problem and problem != store.meta(name).get("controle"):
        log.error("app", f"{name}: niet te controleren op updates, {problem}")
    if found:
        store.set_meta(name, update=True, controle=problem, **found)
    elif problem:
        store.set_meta(name, controle=problem)
    else:
        store.set_meta(name, update=False, versie=[], controle="")


def search(only_if_old=False):
    """Alle apps controleren op de achtergrond, en daarna bijwerken wat automatisch mag."""
    global _searched
    if jobs.busy("zoeken-apps"):
        return
    if only_if_old and _searched is not None and time.monotonic() - _searched < RECENT:
        return
    _searched = time.monotonic()

    def work(_job):
        with ThreadPoolExecutor(PARALLEL) as pool:
            list(pool.map(check, store.names()))
        names = [name for name in store.names() if _automatic(store.meta(name))]
        if names and not jobs.busy("bijwerken-apps"):
            update_many(names)

    jobs.start("zoeken-apps", "Apps controleren op updates", work, quiet=True)


def tick():
    """Vanuit de bewaking: elk uur zoeken."""
    global _next_check
    if time.monotonic() >= _next_check:
        _next_check = time.monotonic() + CHECK_EVERY
        search()


# ---------- bijwerken ----------

def _automatic(meta):
    if not (meta.get("auto") and meta.get("update") and meta.get("actief", True) and appdata.available(meta)):
        return False
    tried = meta.get("geprobeerd") or {}
    return tried.get("nieuw") != meta.get("nieuw") or time.time() - tried.get("tijd", 0) > RETRY_AUTO


def _update(name):
    meta = store.meta(name)
    if not meta.get("update"):
        return  # intussen al bijgewerkt of verwijderd
    store.set_meta(name, geprobeerd={"nieuw": meta.get("nieuw"), "tijd": time.time()})
    try:
        actions.action(name, "update").thread.join()
    except Fout as error:  # bijvoorbeeld net een andere taak bezig
        log.error("app", f"{name}: bijwerken niet gestart ({error})")


def update_many(names):
    """Apps na elkaar bijwerken. Een app die mislukt houdt de rest niet tegen."""
    def work(_job):
        _waiting[:] = names
        try:
            while _waiting:
                _update(_waiting.pop(0))
        finally:
            _waiting.clear()

    return jobs.start("bijwerken-apps", "Apps bijwerken", work, quiet=True)


def update_all():
    names = [name for name in store.names() if store.meta(name).get("update")]
    if names:
        update_many(names)


def waiting():
    return list(_waiting)
