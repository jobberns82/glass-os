"""Routes voor apps en de compose-maker."""
import base64
import os
import re
from .server import Raw, route
from ..apps import actions, appdata, rights, store, updates
from ..compose import edit, model
from ..core import jobs, log, run, validate
from ..core.errors import Fout

@route("GET", "/api/apps")
def apps(request):
    return {"apps": actions.overview(), "jobs": jobs.views(), "appdata": appdata.available(),
            "chosen": appdata.chosen(), "zoekt": jobs.busy("zoeken-apps"), "wacht": updates.waiting()}


@route("POST", "/api/apps/order")
def order(request):
    store.set_order(request.get("names") or [])


@route("GET", r"/api/apps/([^/]+)")
def app(request):
    name = validate.check("app", request.args[0])
    if not store.exists(name):
        raise Fout("Deze app bestaat niet", 404)
    meta = store.meta(name)
    return {"name": name, "text": store.read(name), "title": meta.get("title", ""), "url": meta.get("url", ""),
            "logo": meta.get("logo", 0), "auto": bool(meta.get("auto")),
            "previous": (store.folder(name) / store.PREVIOUS).is_file()}


@route("GET", r"/api/apps/([^/]+)/compose")
def compose_file(request):
    name = validate.check("app", request.args[0])
    if not store.exists(name):
        raise Fout("Deze app bestaat niet", 404)
    return Raw(store.read(name).encode(), "text/yaml; charset=utf-8", f"{name}-docker-compose.yml")


@route("GET", r"/api/apps/([^/]+)/logo")
def logo(request):
    data = (store.folder(request.args[0]) / "logo").read_bytes() if store.meta(request.args[0]).get("logo") else b""
    if not data:
        raise Fout("Geen logo", 404)
    return Raw(data, store.logo_type(data) or "application/octet-stream", keep=True)


def parse_response(text, **extra):
    try:
        return {"text": text, "form": model.form(text), **extra}
    except Fout as error:
        return {"text": text, "form": None, "problem": str(error), **extra}


@route("POST", "/api/compose/parse")
def parse(request):
    text = request.text("text")
    if request.get("new"):
        try:
            text = edit.to_appdata(text)
        except Fout:
            pass
    return parse_response(text)


@route("POST", "/api/compose/edit")
def change(request):
    text, extra = edit.apply(request.text("text"), request.get("edit") or {})
    return parse_response(text, **extra)


def save_logo(name, value):
    try:
        data = base64.b64decode(value.split(",", 1)[-1], validate=True)
    except ValueError:
        raise Fout("Het logo kon niet worden gelezen") from None
    store.save_logo(name, data)


@route("POST", "/api/apps")
def save(request):
    name = validate.check("app", request.text("name"))
    url = request.text("url").strip()
    if url and not re.match(r"https?://[^\s\"'<>]+$", url):
        raise Fout("De link moet beginnen met http:// of https://")
    logo_data = request.text("logo")
    job = actions.save(name, request.text("text"),
                       {"title": request.text("title").strip()[:60], "url": url, "auto": bool(request.get("auto"))},
                       bool(request.get("new")))
    if logo_data:
        save_logo(name, logo_data)
    return {"name": name, "job": bool(job)}


@route("POST", r"/api/apps/([^/]+)/action")
def action(request):
    name = validate.check("app", request.args[0])
    service = request.text("service")
    if service:
        validate.check("service", service)
    actions.action(name, request.text("action"), service or None)


@route("POST", r"/api/apps/([^/]+)/pin")
def pin(request):
    """Op het dashboard tonen of juist niet."""
    store.set_meta(validate.check("app", request.args[0]), vast=bool(request.get("on")))


@route("GET", r"/api/apps/([^/]+)/logs")
def logs(request):
    name = validate.check("app", request.args[0])
    service = request.query.get("service", "")
    extra = [validate.check("service", service)] if service else []
    if extra and service.startswith("-"):
        raise Fout("Ongeldige service")
    result = run.run(actions.command(name, "logs", "--no-color", "--tail", "400", *extra),
                     env=actions.env(name), timeout=30)
    return {"logs": result.out or result.err}


@route("GET", r"/api/apps/([^/]+)/info")
def info(request):
    name = validate.check("app", request.args[0])
    env = actions.env(name)
    return {"folder": str(store.folder(name)), "appdata": env["APPDATA"],
            "mounts": [{"host": h, "image": i} for _, i, h in rights.mounts(store.read(name), env)],
            "containers": actions.containers().get(name, []), **{k: v for k, v in store.meta(name).items()
                                                                 if k in ("rechten", "buiten")}}


@route("POST", r"/api/apps/([^/]+)/give")
def give(request):
    """Een map buiten de appdata aanpassen, alleen op uitdrukkelijk verzoek."""
    name = validate.check("app", request.args[0])
    wanted = request.text("path")
    item = next((o for o in store.meta(name).get("buiten", []) if o["pad"] == wanted), None)
    real = os.path.realpath(wanted)
    if not item or not real.startswith(("/mnt/", "/media/", "/srv/", "/DATA/")) or real.count("/") < 2:
        raise Fout("Deze map kan niet worden aangepast")

    def work(job):
        try:
            changed = rights.give(real, item["uid"], item["gid"])
        except OSError as error:
            raise Fout(f"De eigenaar van {wanted} kon niet worden aangepast ({error.strerror}). Dat kan alleen op een schijf met een Linux-bestandssysteem, zoals ext4.")
        if rights.blocked(item):
            raise Fout(f"De eigenaar van {wanted} is aangepast, maar de map is alleen-lezen. Geef de eigenaar schrijfrechten op de map.")
        job.line(f"{changed} onderdelen aangepast")
        log.add("rechten", f"Eigenaar van {real} gezet op {item['uid']}:{item['gid']}")

    jobs.start(f"app:{name}", f"{name} map aanpassen", work)


@route("POST", "/api/app-updates/check")
def check_updates(request):
    updates.search(only_if_old=request.get("open") is True)


@route("POST", "/api/app-updates/all")
def update_all(request):
    updates.update_all()


@route("POST", r"/api/jobs/clear")
def clear(request):
    jobs.clear(request.text("key"))


@route("GET", "/api/jobs")
def all_jobs(request):
    return {"jobs": jobs.views()}


@route("GET", "/api/jobs/output")
def output(request):
    """De uitvoer van een taak, alleen als iemand die wil zien."""
    job = jobs.get(request.query.get("key", ""))
    return {"lines": job.lines[-200:] if job else []}
