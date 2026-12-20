"""Routes voor virtuele machines."""
from .server import route
from ..core import jobs
from ..core.errors import Fout
from ..machines import vm


@route("GET", "/api/machines")
def overview(request):
    return {"machines": vm.overview(), "problem": vm.problem(), "systems": vm.SYSTEMS, "places": vm.places(),
            "isos": vm.isos(), "jobs": {k: j for k, j in jobs.views().items() if k.startswith(("machine:", "iso"))}}


@route("POST", "/api/machines")
def create(request):
    vm.create(request.body)


@route("POST", r"/api/machines/([^/]+)/action")
def action(request):
    vm.action(request.args[0], request.text("action"))


@route("POST", "/api/machines/iso/download")
def download(request):
    vm.download(request.text("url"), request.text("place"))


@route("PUT", "/api/machines/iso", limit=1 << 50)
def upload(request):
    try:
        length = int(request.handler.headers.get("Content-Length") or 0)
    except ValueError:
        raise Fout("Ongeldig verzoek") from None
    vm.receive(request.handler.rfile, length, request.query.get("place", ""), request.query.get("name", ""))
