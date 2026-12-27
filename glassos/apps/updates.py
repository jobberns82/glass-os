"""Zoeken naar app-updates. Eerst vraagt glassOS voor alle apps bij de registry alleen de digest van de nieuwste image op
en vergelijkt die met wat er draait; er wordt niets opgehaald. Kan dat niet (privé-image, lokaal gebouwd), dan haalt
glassOS de image daarna op en vergelijkt de ID's."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

from . import actions, appdata, registry, store
from ..core import jobs, log, run
from ..core.errors import Fout


PARALLEL = 8
PULL_EVERY = 12 * 3600
_pulled = {}  # app -> laatste keer opgehaald om te vergelijken
LABEL = '{{.Id}} {{index .Config.Labels "org.opencontainers.image.version"}}'


def _image(ref):
    """Id en versielabel van een image; de versie is leeg als de maker geen label zet."""
    result = run.run(["docker", "image", "inspect", "-f", LABEL, ref], timeout=30)
    parts = result.out.split() if result.ok else []
    return (parts[0], parts[1] if len(parts) > 1 and parts[1] != "<no" else "") if parts else ("", "")


def outdated(name):
    """Na het ophalen: (versie nu, versie nieuw) als een container nog een ouder image draait, anders None."""
    for image, running in _running(name):
        latest, new_version = _image(image)
        if latest and running != latest:
            return _image(running)[1], new_version
    return None


def _running(name):
    """(image-verwijzing, image-ID) van elke container van de app."""
    found = []
    for container in actions.containers().get(name, []):
        # Na het ophalen toont 'docker ps' bij een oude container het image-ID in plaats van de naam,
        # dus de naam komt uit de container zelf.
        current = run.run(["docker", "inspect", "-f", "{{.Config.Image}} {{.Image}}", container["name"]], timeout=30)
        if current.ok and len(current.out.split()) == 2:
            found.append(tuple(current.out.split()))
    return found


def _local(image_id):
    """(digests, versielabel) van een image dat draait."""
    result = run.run(["docker", "image", "inspect", "-f",
                      '{{json .RepoDigests}} {{index .Config.Labels "org.opencontainers.image.version"}}', image_id], timeout=30)
    text, _, label = result.out.partition("] ")
    try:
        digests = {d.split("@")[1] for d in json.loads(text + "]") if "@" in d} if result.ok else set()
    except ValueError:
        digests = set()
    return digests, "" if label.strip() in ("", "<no value>") else label.strip()


def by_registry(name):
    """Geeft (versie nu, zoekfunctie voor de nieuwe versie) bij een update, anders None.
    Onbereikbaar als vergelijken niet kan."""
    for image, running in _running(name):
        ref = registry.parse(image)
        if not ref:
            continue  # vastgezet op een versie
        digests, current = _local(running)
        if not digests:
            raise registry.Onbereikbaar("het image draait zonder digest, bijvoorbeeld lokaal gebouwd")
        newest = registry.digest(*ref)
        if newest not in digests:
            return current, lambda: registry.version(ref[0], ref[1], newest)
    return None


def by_pull(name):
    """Voor images die niet te vergelijken zijn: ophalen en dan vergelijken. Geeft (versie nu, versie nieuw) of None."""
    result = run.run(actions.command(name, "pull", "-q", "--ignore-buildable"), env=actions.env(name), timeout=1800)
    if not result.ok:
        raise Fout("ophalen mislukt")
    return outdated(name)


def _finish(name, found, job):
    if job:
        job.line(f"{name}: {'update beschikbaar' if found else 'actueel'}")
    if found and store.meta(name).get("auto") and store.meta(name).get("actief", True) and appdata.available(store.meta(name)):
        try:
            actions.action(name, "update")
        except Fout as error:  # bijvoorbeeld net een andere taak bezig; de volgende ronde opnieuw
            log.error("app", f"{name}: automatisch bijwerken niet gestart ({error})")


def _ask(name, job):
    """Vergelijken via de registry. False als dat voor deze app niet kan."""
    try:
        found = by_registry(name)
    except registry.Onbereikbaar:
        return False
    if not found:
        store.set_meta(name, update=False, versie=[])
    else:
        # De update meteen tonen; het versienummer kost extra vragen en volgt daarna.
        current, version = found
        if not store.meta(name).get("update"):
            store.set_meta(name, update=True, versie=[current, ""])
        newest = version()
        if store.meta(name).get("update"):  # intussen niet al bijgewerkt
            store.set_meta(name, versie=[current, newest])
    _finish(name, found, job)
    return True


def _pull(name, job):
    _pulled[name] = time.time()
    try:
        found = by_pull(name)
    except Fout:
        log.error("app", f"{name}: controleren op updates mislukt")
        return
    store.set_meta(name, update=bool(found), versie=list(found) if found else [])
    _finish(name, found, job)


def _safe(work, name, job):
    if jobs.busy(f"app:{name}"):
        return True
    try:
        return work(name, job)
    except Exception as error:  # één app die faalt mag de controle van de rest niet afbreken
        log.error("app", f"{name}: controleren op updates mislukt ({error!r})")
        return True


def ask(job=None):
    """Alle apps tegelijk vergelijken (maximaal PARALLEL). Geeft de apps waarvoor dat niet kan."""
    names = store.names()
    with ThreadPoolExecutor(PARALLEL) as pool:
        done = list(pool.map(lambda name: _safe(_ask, name, job), names))
    return [name for name, ok in zip(names, done) if ok is False]


def pull(names, job=None):
    """De overgebleven apps één voor één ophalen en vergelijken."""
    for name in names:
        _safe(_pull, name, job)


def start(asked=False):
    """Zoeken op de achtergrond. Ophalen is een eigen taak, zodat een grote download de andere apps en een
    volgende zoekopdracht nooit ophoudt. Vanzelf wordt een app hooguit eens per PULL_EVERY opgehaald."""
    if jobs.busy("app-updates"):
        return  # er wordt al gezocht

    def work(job):
        rest = [n for n in ask(job) if asked or time.time() - _pulled.get(n, 0) > PULL_EVERY]
        if rest and not jobs.busy("app-ophalen"):
            jobs.start("app-ophalen", "Apps ophalen om te vergelijken", lambda j: pull(rest, j))

    jobs.start("app-updates", "Apps controleren op updates", work)
