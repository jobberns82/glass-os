import json
from conftest import FIXTURES, finish
import pytest
from glassos.apps import actions, store, updates

from glassos.core import jobs, run
from glassos.core.errors import Fout

SIMPLE = "services:\n  web:\n    image: nginx\n    ports:\n      - \"8080:80\"\n"


def test_installeren_bewaren_en_vorige_versie(root):
    finish(actions.save("web", SIMPLE, {"title": "Web"}, True))
    assert jobs.get("app:web").state == "klaar"
    finish(actions.save("web", SIMPLE.replace("8080", "9090"), {}, False))
    assert "8080" in (store.folder("web") / store.PREVIOUS).read_text()
    app = actions.overview()[0]
    assert app["port"] == 9090 and app["state"] == "aan"


def test_afgekeurde_compose_houdt_vorige_actief(root):
    finish(actions.save("web", SIMPLE, {}, True))
    root.fake.fail["config -q"] = "service \"web\" has neither an image nor a build context specified"
    with pytest.raises(Fout, match="geen image"):
        actions.save("web", SIMPLE + "# nieuw\n", {}, False)
    assert store.read("web") == SIMPLE


def test_verplichte_velden(root):
    with pytest.raises(Fout, match="DC_PASS"):
        actions.save("snatch", (FIXTURES / "snatch.yml").read_text(), {}, True)


def test_een_taak_per_app(root):
    import threading
    gate = threading.Event()
    job = jobs.start("app:x", "x", lambda j: gate.wait(5))
    with pytest.raises(Fout, match="loopt al"):
        jobs.start("app:x", "y", lambda j: None)
    gate.set()
    finish(job)


def test_fout_in_gewone_taal(root):
    root.fake.fail["up -d"] = "Bind for 0.0.0.0:80 failed: port is already allocated"
    job = finish(actions.save("web", SIMPLE, {}, True))
    assert job.state == "mislukt" and "al in gebruik" in job.error


def test_ongeldige_naam(root):
    for name in ("../x", "-x", "X", "a b", ""):
        with pytest.raises(Fout):
            actions.save(name, SIMPLE, {}, True)


def test_app_wacht_op_appdata_schijf(root):
    finish(actions.save("web", SIMPLE, {}, True))
    store.set_meta("web", appdata=str(root.path / "mnt/Weg/appdata"))
    job = finish(actions.action("web", "start"))
    assert job.state == "mislukt" and "niet aangekoppeld" in job.error


def test_update_gevonden(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    original = root.fake.docker

    asked = []

    def docker(args):
        if args[1] == "inspect":
            return run.Result(0, "nginx:latest sha256:old\n")
        if args[1:3] == ["image", "inspect"]:
            asked.append(args[-1])
            return run.Result(0, "sha256:new 1.2.0" if args[-1] == "nginx:latest" else "sha256:old 1.1.0")
        return original(args)

    monkeypatch.setattr(root.fake, "docker", docker)
    updates.pull(updates.ask())
    assert store.meta("web")["update"] and asked[-2:] == ["nginx:latest", "sha256:old"]
    assert store.meta("web")["versie"] == ["1.1.0", "1.2.0"]


def test_geen_update(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    original = root.fake.docker

    def docker(args):
        if args[1] == "inspect":
            return run.Result(0, "nginx:latest sha256:same\n")
        if args[1:3] == ["image", "inspect"]:
            return run.Result(0, "sha256:same <no value>")
        return original(args)

    monkeypatch.setattr(root.fake, "docker", docker)
    updates.pull(updates.ask())
    assert not store.meta("web")["update"]


def test_backup_heen_en_terug(root):
    from glassos.apps import backup
    finish(actions.save("web", SIMPLE, {"title": "Web", "url": "http://x.lan:8080"}, True))
    store.save_logo("web", b"\x89PNG logo")
    data = backup.export()
    assert data["apps"][0]["compose"] == SIMPLE and data["apps"][0]["logo"]
    result = backup.restore(data)
    assert result["done"] == [] and "bestaat al" in result["skipped"][0]
    store.delete("web")
    data["apps"].append({"name": "../kwaad", "compose": SIMPLE})
    data["apps"].append({"name": "vreemd", "compose": SIMPLE, "meta": {"appdata": "/etc", "actief": False}})
    result = backup.restore(data)
    assert result["done"] == ["App web", "App vreemd"] and "Ongeldige appnaam" in result["skipped"][0]
    finish(jobs.get("app:web"))
    assert store.meta("web")["title"] == "Web" and store.meta("web")["logo"]
    assert "appdata" not in store.meta("vreemd") and not jobs.get("app:vreemd")
    with pytest.raises(Fout, match="geen back-up"):
        backup.restore({"apps": []})


def _accounts(monkeypatch, root, present):
    from glassos.system import users
    monkeypatch.setattr(users, "listing", lambda: [dict(u) for u in present])
    (root.path / "etc").mkdir(exist_ok=True)
    (root.path / "etc/shadow").write_text("job:$y$j9T$zout$hash:19000:0:99999:7:::\nlocked:!:19000::::::\n")


def test_backup_bevat_gebruikers_en_instellingen(root, monkeypatch):
    from glassos.apps import backup
    _accounts(monkeypatch, root, [{"name": "job", "uid": 1000, "full": "Job", "home": "/home/job"},
                                  {"name": "locked", "uid": 1001, "full": "", "home": "/home/locked"}])
    data = backup.export()
    assert data["formaat"] == 2
    assert data["gebruikers"][0] == {"name": "job", "full": "Job", "uid": 1000, "hash": "$y$j9T$zout$hash"}
    assert data["gebruikers"][1]["hash"] == ""  # alleen echte hashes, nooit iets anders
    assert data["instellingen"]["timezone"]


def test_gebruiker_terugzetten_met_zelfde_nummer(root, monkeypatch):
    from glassos.apps import backup
    from glassos.system import users
    present = []
    _accounts(monkeypatch, root, present)

    def add(args, *a, **k):
        if args[0] == "useradd":
            name = args[-1]
            uid = int(args[args.index("-u") + 1]) if "-u" in args else 1001
            present.append({"name": name, "uid": uid, "full": "", "home": f"/home/{name}"})
        return None

    monkeypatch.setattr(users.run, "must", add)
    data = {"soort": backup.KIND, "gebruikers": [
        {"name": "job", "full": "Job", "uid": 1000, "hash": "$y$j9T$zout$hash"},
        {"name": "ander", "full": "", "uid": 1000, "hash": "geen hash; rm -rf"},
        {"name": "../kwaad", "uid": 1002}]}
    result = backup.restore(data)
    assert result["done"][0] == "Gebruiker job" and "nieuw nummer 1001 (was 1000)" in result["done"][1]
    assert "Ongeldige gebruikersnaam" in result["skipped"][0]
    assert backup.restore(data)["done"] == []  # bestaande gebruikers blijven met rust


def test_terugzetten_stopt_als_appdata_schijf_ontbreekt(root):
    from glassos.apps import backup
    data = {"soort": backup.KIND, "instellingen": {"appdata_mount": "/mnt/Weg"}, "apps": [{"name": "web", "compose": SIMPLE}]}
    with pytest.raises(Fout, match="Koppel die eerst aan"):
        backup.restore(data)
    assert not store.exists("web")


def test_eigen_volgorde(root):
    for name in ("a", "b", "c"):
        store.save(name, SIMPLE)
    store.set_order(["c", "onbekend", "a", "c"])
    assert store.names() == ["c", "a", "b"]
    store.save("d", SIMPLE)
    assert store.names() == ["c", "a", "b", "d"]


def test_ongebruikte_images_opruimen(root):
    from glassos.apps import images
    finish(actions.save("web", SIMPLE, {}, True))
    root.fake.images = [
        {"id": "sha256:oud", "tags": [], "size": 500},
        {"id": "sha256:ander", "tags": [("redis", "7")], "size": 900},
        {"id": "sha256:draait", "tags": [("redis", "6")], "size": 700},
        {"id": "sha256:app", "tags": [("nginx", "latest")], "size": 100},
    ]
    root.fake.used_images = ["sha256:draait"]
    found = images.unused()
    # nginx staat in de compose van een geïnstalleerde app en blijft, ook zonder container
    assert [i["id"] for i in found] == ["sha256:ander", "sha256:oud"]
    assert images.clean() == {"removed": 2, "freed": 1400, "failed": []}
    assert [i["id"] for i in root.fake.images] == ["sha256:draait", "sha256:app"]
    assert images.unused() == []


def test_opruimen_meldt_wat_docker_weigert(root):
    from glassos.apps import images
    root.fake.images = [{"id": "sha256:laag", "tags": [], "size": 300}, {"id": "sha256:los", "tags": [("redis", "7")], "size": 200}]
    root.fake.rm_fails = {"sha256:laag"}
    result = images.clean()
    assert result["removed"] == 1 and result["freed"] == 200
    assert len(result["failed"]) == 1 and "dependent child images" in result["failed"][0]


def test_opruimen_image_met_naam_maar_zonder_tag(root):
    from glassos.apps import images
    root.fake.images = [{"id": "sha256:oud", "tags": [("homebridge/homebridge", "<none>")], "size": 400}]
    assert [i["tags"] for i in images.unused()] == [[]]
    assert images.clean() == {"removed": 1, "freed": 400, "failed": []}
    assert root.fake.images == []


def test_alle_composes_in_een_zip(root):
    import io
    import zipfile
    from glassos.apps import backup
    finish(actions.save("web", SIMPLE, {"title": "Web"}, True))
    actions.save("tweede", SIMPLE, {"title": "Tweede", "actief": False}, True)
    with zipfile.ZipFile(io.BytesIO(backup.composes_zip())) as archive:
        assert sorted(archive.namelist()) == ["tweede-docker-compose.yml", "web-docker-compose.yml"]
        assert archive.read("web-docker-compose.yml").decode() == SIMPLE
    assert backup.composes_filename().startswith("glassos-composes-") and backup.composes_filename().endswith(".zip")


def _register(monkeypatch, root, local_digests, remote, label="1.1.0"):
    """Nagebootste Docker en registry: wat de container draait en wat de registry nu onder de tag heeft."""
    from glassos.apps import registry
    original, calls = root.fake.docker, []

    def docker(args):
        calls.append(args)
        if args[1] == "inspect":
            return run.Result(0, "nginx:latest sha256:old\n")
        if args[1:3] == ["image", "inspect"]:
            return run.Result(0, json.dumps([f"nginx@{d}" for d in local_digests]) + f" {label}")
        return original(args)

    def fetch(url, method="GET", token=""):
        if method == "HEAD":
            return 200, {"docker-content-digest": remote}, b""
        if "/manifests/" in url:
            return 200, {}, json.dumps({"config": {"digest": "sha256:cfg"}}).encode()
        return 200, {}, json.dumps({"config": {"Labels": {"org.opencontainers.image.version": "1.2.0"}}}).encode()

    monkeypatch.setattr(root.fake, "docker", docker)
    monkeypatch.setattr(registry, "fetch", fetch)
    return calls


def test_update_zonder_iets_op_te_halen(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    calls = _register(monkeypatch, root, ["sha256:aaa"], "sha256:bbb")
    updates.pull(updates.ask())
    assert store.meta("web")["update"] and store.meta("web")["versie"] == ["1.1.0", "1.2.0"]
    assert not [c for c in calls if "pull" in c]  # alleen de registry is gevraagd


def test_actueel_als_de_digest_gelijk_is(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    calls = _register(monkeypatch, root, ["sha256:aaa", "sha256:bbb"], "sha256:bbb")
    updates.pull(updates.ask())
    assert not store.meta("web")["update"] and not [c for c in calls if "pull" in c]


def test_zonder_digest_valt_terug_op_ophalen(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    calls = _register(monkeypatch, root, [], "sha256:bbb")  # lokaal gebouwd: geen digest
    updates.pull(updates.ask())
    assert [c for c in calls if "pull" in c]


def test_image_verwijzingen_lezen():
    from glassos.apps.registry import parse
    assert parse("nginx") == ("docker.io", "library/nginx", "latest")
    assert parse("linuxserver/sonarr:4") == ("docker.io", "linuxserver/sonarr", "4")
    assert parse("ghcr.io/jobberns82/files:latest") == ("ghcr.io", "jobberns82/files", "latest")
    assert parse("localhost:5000/app") == ("localhost:5000", "app", "latest")
    assert parse("nginx@sha256:abc") is None and parse("sha256:abc") is None


def test_sleutel_gaat_niet_mee_bij_doorverwijzing(monkeypatch):
    """Registries sturen een image-onderdeel door naar opslag, en die weigert een vreemde sleutel."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from glassos.apps import registry
    gezien = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            gezien[self.path] = self.headers.get("Authorization")
            self.send_response(302 if self.path == "/blob" else 200)
            if self.path == "/blob":
                self.send_header("Location", "/opslag")
            self.end_headers()

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    assert registry.fetch(f"http://127.0.0.1:{server.server_port}/blob", token="geheim")[0] == 200
    server.shutdown()
    assert gezien == {"/blob": "Bearer geheim", "/opslag": None}


def test_verwijderde_app_laat_geen_map_achter(root):
    from glassos.apps import store
    store.save("weg", "services: {}")
    store.delete("weg")
    store.set_meta("weg", update=True)                              # een updatecontrole die net te laat klaar is
    assert not store.folder("weg").exists()


def test_waarschuwing_bij_container_die_niet_start(root):
    from glassos.apps import store
    from glassos.system import warnings
    store.save("demo", "services:\n  a:\n    image: x\n")
    rij = {"Id": "a", "Names": ["/demo-a-1"], "State": "created", "Status": "Created", "Image": "x",
           "Labels": {"com.docker.compose.project": "demo", "com.docker.compose.service": "a"}}
    root.fake.api = lambda path: [rij] if path.startswith("/containers") else {}
    assert [w["tekst"] for w in warnings.current()] == ["demo: container a is niet gestart"]


def test_niets_opruimen_als_docker_niet_antwoordt(root):
    from glassos.apps import images
    root.fake.images = [{"id": "sha256:draait", "tags": [("redis", "6")], "size": 700}]

    def weg(path):
        raise Fout("Docker antwoordt niet")
    root.fake.api = weg
    with pytest.raises(Fout, match="antwoordt niet"):               # anders lijkt alles ongebruikt
        images.clean()
    assert len(root.fake.images) == 1


def test_vastgezette_app_blijft_dat_na_terugzetten(root):
    from glassos.apps import actions, backup, store
    store.save("demo", "services:\n  a:\n    image: x\n")
    assert actions.overview()[0]["pinned"] is False
    store.set_meta("demo", vast=True)
    assert actions.overview()[0]["pinned"] is True
    data = backup.export()
    store.delete("demo")
    backup.restore(data)
    assert actions.overview()[0]["pinned"] is True


def test_trage_app_houdt_de_rest_niet_op(root, monkeypatch):
    """Een app die opgehaald moet worden komt na de andere, en een nieuwe zoekopdracht kan intussen gewoon."""
    import threading
    from glassos.apps import registry
    for name in ("aaa", "web"):
        finish(actions.save(name, SIMPLE.replace("8080", "80" + str(len(name)) + name[0].encode().hex()[:1]), {}, True))
    wait, seen = threading.Event(), []

    def ask(name):
        seen.append(name)
        if name == "aaa":
            raise registry.Onbereikbaar("privé")
        return "1.0.0", lambda: "1.1.0"

    monkeypatch.setattr(updates, "by_registry", ask)
    monkeypatch.setattr(updates, "by_pull", lambda name: wait.wait(20) and None)
    monkeypatch.setattr(updates, "_pulled", {})
    updates.start(asked=True)
    finish(jobs.get("app-updates"))
    assert store.meta("web")["update"] and store.meta("web")["versie"] == ["1.0.0", "1.1.0"]
    assert jobs.busy("app-ophalen")
    updates.start(asked=True)
    finish(jobs.get("app-updates"))
    assert seen.count("web") == 2
    wait.set()
    finish(jobs.get("app-ophalen"))
    updates.start()  # vanzelf: niet opnieuw ophalen binnen 12 uur
    finish(jobs.get("app-updates"))
    assert not jobs.busy("app-ophalen")


def test_update_is_zichtbaar_voor_het_versienummer(root, monkeypatch):
    finish(actions.save("web", SIMPLE, {}, True))
    shown = []

    def version():
        shown.append((store.meta("web").get("update"), store.meta("web").get("versie")))
        return "1.1.0"

    monkeypatch.setattr(updates, "by_registry", lambda name: ("1.0.0", version))
    updates.ask()
    assert shown == [(True, ["1.0.0", ""])] and store.meta("web")["versie"] == ["1.0.0", "1.1.0"]
