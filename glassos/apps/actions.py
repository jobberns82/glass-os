"""Docker-handelingen voor apps, altijd als achtergrondtaak."""
import functools
from . import appdata, rights, store
from ..compose import model, validate as compose_check, variables, yamltext as y
from ..core import jobs, log, paths, run
from ..core.errors import Fout


def env(name):
    return {"APPDATA": str(appdata.root_for(store.meta(name))), "AppID": name}


def command(name, *args):
    return ["docker", "compose", "-p", name, "--project-directory", str(store.folder(name)),
            "-f", str(store.compose_file(name)), *args]


def compose(job, name, *args):
    job.line("$ docker compose " + " ".join(args))
    if run.stream(command(name, *args), job.line, env=env(name)):
        errors = "\n".join(job.lines[-6:])
        raise Fout(explain(errors))


def explain(output):
    known = [("port is already allocated", "Een poort is al in gebruik door een andere app"),
             ("address already in use", "Een poort is al in gebruik op de server"),
             ("manifest unknown", "Deze image of versie bestaat niet"),
             ("pull access denied", "Deze image bestaat niet of is niet openbaar"),
             ("no such host", "Geen verbinding met de downloadserver; controleer het netwerk"),
             ("no space left", "De schijf is vol"),
             ("Cannot connect to the Docker daemon", "Docker draait niet"),
             ("is already in use by container", "Er bestaat al een container met deze naam")]
    for needle, message in known:
        if needle.lower() in output.lower():
            return message
    lines = [l for l in output.strip().splitlines() if not l.startswith("$")]
    return lines[-1] if lines else "Docker gaf een fout"


def image_user(image):
    result = run.run(["docker", "image", "inspect", "-f", "{{.Config.User}}", image], timeout=30)
    return result.out.strip() if result.ok else ""


def other_paths(name):
    found = []
    for other in store.names():
        if other != name:
            try:
                found += [host for _, _, host in rights.mounts(store.read(other), env(other))]
            except (Fout, OSError):
                continue
    return found


def fix_rights(name):
    appdata.require(store.meta(name))
    changed, notes, outside = rights.apply(store.read(name), env(name), env(name)["APPDATA"],
                                           image_user, other_paths(name),
                                           [str(paths.p(b)) for b in ("/mnt", "/media", "/srv", "/DATA", "/home")])
    for note in notes:
        log.error("rechten", f"{name}: {note}")
    store.set_meta(name, rechten=notes, buiten=outside)
    return changed, notes


def _prepare(job, name):
    changed, notes = fix_rights(name)
    job.notes += notes
    if changed:
        job.line(f"Rechten gezet op {changed} onderdelen")


def up(job, name, pull=False):
    """Zet de app aan met de huidige compose. Met pull eerst de nieuwste images: bijwerken dus. Een app die uit staat,
    wordt dan wel vernieuwd maar blijft uit."""
    meta = store.meta(name)
    appdata.require(meta)
    if pull:
        compose(job, name, "pull", "--ignore-buildable")
    else:
        compose(job, name, "pull", "--ignore-buildable", "--policy", "missing")
    _prepare(job, name)
    if pull and not meta.get("actief", True):
        compose(job, name, "up", "--no-start", "--remove-orphans")
    else:
        compose(job, name, "up", "-d", "--remove-orphans")
        store.set_meta(name, actief=True)
    if pull:
        store.set_meta(name, update=False, versie=[], controle="")


def action(name, what, service=None):
    if not store.exists(name):
        raise Fout("Deze app bestaat niet", 404)
    extra = [service] if service else []
    if service and service not in [s["name"] for s in model.form(store.read(name))["services"]]:
        raise Fout("Deze container hoort niet bij de app")
    titles = {"start": "starten", "stop": "stoppen", "restart": "herstarten", "update": "bijwerken",
              "rechten": "rechten herstellen", "delete": "verwijderen"}
    if what not in titles:
        raise Fout("Onbekende actie")

    def work(job):
        if what == "stop":
            compose(job, name, "stop", *extra)
            if not service:
                store.set_meta(name, actief=False)
        elif what == "restart":
            appdata.require(store.meta(name))
            _prepare(job, name)
            compose(job, name, "restart", *extra)
        elif what == "start" and service:
            appdata.require(store.meta(name))
            _prepare(job, name)
            compose(job, name, "up", "-d", service)
        elif what in ("start", "update"):
            up(job, name, pull=what == "update")
        elif what == "rechten":
            changed, notes = fix_rights(name)
            job.notes += notes
            job.notes.append(f"{changed} onderdelen aangepast")
        elif what == "delete":
            compose(job, name, "down", "--remove-orphans")
            store.delete(name)

    return jobs.start(f"app:{name}", f"{name} {titles[what]}", work)


def save(name, text, meta, new):
    """Controleer, bewaar en start. Bij een fout blijft de vorige versie actief."""
    if new and store.exists(name):
        raise Fout("Er bestaat al een app met deze naam")
    if jobs.busy(f"app:{name}"):
        raise Fout("Er loopt al een taak voor deze app", 409)
    data = model.form(text)
    if not data["services"]:
        raise Fout("De compose heeft geen services")
    if data["missing"]:
        raise Fout("Nog in te vullen: " + ", ".join(m["name"] for m in data["missing"]),
                   data={"missing": data["missing"]})
    compose_check.validate(text, name, env(name), str(store.folder(name)) if store.exists(name) else None)
    changed = not store.exists(name) or store.read(name) != text
    store.save(name, text)
    if new:
        meta = {**meta, "appdata": str(appdata.root())}
    store.set_meta(name, **meta)
    log.add("app", f"{name} {'toegevoegd' if new else 'opgeslagen'}")
    if new or (changed and store.meta(name).get("actief", True)):
        return jobs.start(f"app:{name}", f"{name} {'installeren' if new else 'toepassen'}",
                          lambda job: up(job, name))
    return None


def containers():
    """Alle containers per compose-project. Leeg als Docker niet antwoordt."""
    try:
        listing = run.api("/containers/json?all=1")
    except Fout:
        return {}
    projects = {}
    for item in listing:
        labels = item.get("Labels") or {}
        project = labels.get("com.docker.compose.project")
        if project:
            projects.setdefault(project, []).append({
                "name": (item.get("Names") or [item["Id"][:12]])[0].lstrip("/"), "service": labels.get("com.docker.compose.service", ""),
                "state": item.get("State", ""), "status": item.get("Status", ""), "image": item.get("Image", "")})
    return projects


@functools.lru_cache(maxsize=256)  # een compose verandert zelden en YAML lezen is traag
def web_port(text, name):
    """Eerste gepubliceerde tcp-poort, voor de link naar de app."""
    for service in (y.get(y.parse(text), "services") or y.MappingNode("", [])).value:
        ports = y.get(service[1], "ports")
        for item in ports.value if isinstance(ports, y.Seq) else []:
            row = model.port_row(item)
            host = variables.interpolate(row["host"], {"AppID": name})
            if host.isdigit() and row["protocol"] != "udp":
                return int(host)
    return None


def overview():
    running = containers()
    apps = []
    for name in store.names():
        meta = store.meta(name)
        own = running.get(name, [])
        up_count = sum(c["state"] == "running" for c in own)
        state = "uit"
        if own:
            state = "aan" if up_count == len(own) else "deels" if up_count else "uit"
        try:
            port = web_port(store.read(name), name)
        except Fout:
            port = None
        apps.append({"name": name, "title": meta.get("title") or name, "url": meta.get("url", ""),
                     "port": port, "logo": meta.get("logo", 0), "state": state, "containers": own,
                     "update": bool(meta.get("update")), "versie": meta.get("versie") or [], "controle": meta.get("controle", ""),
                     "pinned": bool(meta.get("vast")), "wanted": meta.get("actief", True), "notes": meta.get("rechten", []),
                     "outside": [o for o in meta.get("buiten", []) if rights.blocked(o)]})
    return apps
