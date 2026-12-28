"""Login, Origin-controle, sessies, shares en bestanden."""
import http.client
import json
import os
import threading
import pytest
from conftest import finish
from glassos.core.errors import Fout
from glassos.system import auth, files, shares
from glassos.web import server


@pytest.fixture
def web(root):
    httpd = server.create(0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    auth._failures.clear()

    def call(method, path, body=None, origin=True, cookie=""):
        connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
        headers = {"Cookie": cookie}
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{httpd.server_port}" if origin is True else origin
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        return response.status, dict(response.headers), response.read()

    call.port = httpd.server_port
    yield call
    httpd.shutdown()


def sign_in(web):
    status, headers, _ = web("POST", "/api/login", {"user": "job", "password": "glassos"})
    assert status == 200 and "HttpOnly" in headers["Set-Cookie"]
    return headers["Set-Cookie"].split(";")[0]


def test_alles_achter_login(web):
    assert web("GET", "/api/apps")[0] == 401
    cookie = sign_in(web)
    status, headers, _ = web("GET", "/api/apps", cookie=cookie)
    assert status == 200 and headers["Cache-Control"] == "no-store"


def test_origin(web):
    cookie = sign_in(web)
    for origin in (False, "http://kwaad.example"):
        assert web("POST", "/api/logout", {}, origin=origin, cookie=cookie)[0] == 403


def test_beginschermicoon_en_manifest(web):
    status, headers, body = web("GET", "/manifest.webmanifest")
    assert status == 200 and headers["Content-Type"] == "application/manifest+json"
    for icon in [i["src"] for i in json.loads(body)["icons"]] + ["apple-touch-icon.png"]:
        status, headers, body = web("GET", "/" + icon)
        assert status == 200 and body.startswith(b"\x89PNG")


def test_geen_uitbraak_uit_webmap(web):
    assert web("GET", "/../VERSIE")[0] == 404
    assert web("GET", "/%2e%2e/glassos/__main__.py")[0] == 404


def test_ongeldige_lengte(root):
    import socket
    httpd = server.create(0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    for length in ("-1", "abc"):
        with socket.create_connection(("127.0.0.1", httpd.server_port), timeout=5) as sock:
            sock.sendall(f"POST /api/login HTTP/1.1\r\nHost: h\r\nOrigin: http://h\r\n"
                         f"Content-Length: {length}\r\n\r\n".encode())
            assert sock.recv(100).startswith(b"HTTP/1.1 400")
    httpd.shutdown()


def test_geen_half_account_of_lege_sharenaam(root):
    from glassos.system import users
    with pytest.raises(Fout):
        users.create("nieuw", "wacht\nwoord")
    assert not any(c[0] == "useradd" for c in root.fake.calls)
    with pytest.raises(Fout):
        shares.save("   ", "/mnt", [], ["job"])


def test_rem_op_raden(web):
    for _ in range(5):
        web("POST", "/api/login", {"user": "job", "password": "fout"})
    assert web("POST", "/api/login", {"user": "job", "password": "glassos"})[0] == 429


def test_root_kan_niet_inloggen(root):
    assert not auth.verify("root", "glassos")


def request_(**kw):
    return shares.save(**{"name": "Media", "path": "/mnt/Media 2", "read": [], "write": ["job"], **kw})


def test_share_raakt_bestaande_data_niet(root, monkeypatch):
    folder = root.path / "mnt/Media 2"
    folder.mkdir(parents=True)
    (folder / "film").write_text("x")
    changed = []
    monkeypatch.setattr(shares, "chown_tree", lambda *a: changed.append(a))
    monkeypatch.setattr(shares.pwd, "getpwnam", lambda n: type("U", (), {"pw_uid": 1000, "pw_gid": 1000}))
    real = os.stat

    def stat(path, *a, **k):
        info = real(path, *a, **k)
        if str(path) == str(folder):
            return os.stat_result((info.st_mode, 1, 1, 1, 0, 0, 0, 0, 0, 0))
        return info

    monkeypatch.setattr(shares.os, "stat", stat)
    assert "Geen schrijftoegang" in shares.inspect("/mnt/Media 2", ["job"])["warning"]
    request_()
    assert not changed
    request_(take_ownership=True, new=False)
    assert changed
    text = (root.path / "etc/samba/glassos.conf").read_text()
    assert "force user = job" in text and "write list = job" in text
    assert (root.path / "etc/samba/smb.conf").read_text().count(shares.INCLUDE) == 1


def test_shares_zichtbaar_in_netwerk(monkeypatch):
    from glassos.system import packages
    assert {"avahi-daemon", "wsdd2"} <= set(packages.ALLOWED["samba"])
    monkeypatch.setattr(shares.paths, "DEV", False)
    monkeypatch.setattr(shares.shutil, "which", lambda name: name != "wsdd2" and f"/usr/sbin/{name}")
    assert not shares.visible()
    monkeypatch.setattr(shares.shutil, "which", lambda name: f"/usr/sbin/{name}")
    assert shares.visible()


def test_share_buiten_toegestane_mappen(root):
    for path in ("/etc", "/", "/mnt", "/mnt/../etc"):
        with pytest.raises(Fout):
            shares.check_path(path)


def test_bestanden(root, monkeypatch):
    monkeypatch.setattr(files, "adopt", lambda *a: None)
    base = root.path / "mnt/Media"
    base.mkdir(parents=True)
    files.make_folder("/mnt/Media", "A B")
    (base / "A B/x").write_text("1")
    (base / "doel").mkdir()
    (base / "doel/A B").mkdir()
    finish(files.paste(["/mnt/Media/A B"], "/mnt/Media/doel", False))
    assert (base / "doel/A B (2)/x").read_text() == "1"
    finish(files.paste(["/mnt/Media/A B"], "/mnt/Media/doel", True))
    assert not (base / "A B").exists()
    with pytest.raises(Fout):
        files.paste(["/mnt/Media/doel"], "/mnt/Media/doel", True)
    with pytest.raises(Fout):
        files.listing("/etc")
    (base / "uit").symlink_to("/etc")
    with pytest.raises(Fout):
        files.listing("/mnt/Media/uit")


def test_bestanden_verwijderen(root, monkeypatch):
    base = root.path / "mnt/Media"
    (base / "map/sub").mkdir(parents=True)
    (base / "map/sub/x").write_text("1")
    (base / "los.txt").write_text("1")
    (base / "link").symlink_to(root.path / "mnt/Media/map")
    finish(files.delete(["/mnt/Media/link", "/mnt/Media/los.txt"]))
    assert (base / "map/sub/x").exists() and not os.path.lexists(base / "link") and not (base / "los.txt").exists()
    for wrong in (["/mnt/Media"], ["/mnt"], ["/etc/passwd"], ["/mnt/Media/weg"], []):
        with pytest.raises(Fout):
            files.delete(wrong)
    inside = files.mounts_inside
    monkeypatch.setattr(files, "mounts_inside", lambda folder: True)
    finish(files.delete(["/mnt/Media/map"]))
    assert (base / "map/sub/x").exists()
    monkeypatch.setattr(files, "mounts_inside", inside)
    finish(files.delete(["/mnt/Media/map"]))
    assert not (base / "map").exists()


def test_sessies_vervallen_na_nieuw_wachtwoord(root):
    from glassos.system import auth
    eigen = auth.login("job", "glassos", "1.1.1.1")
    ander = auth.login("job", "glassos", "2.2.2.2")
    auth.end_sessions("job", eigen)
    assert auth.user(eigen) == "job" and auth.user(ander) is None
    auth.end_sessions("job")
    assert auth.user(eigen) is None


def test_backup_downloaden_en_herstarten(web, root):
    cookie = sign_in(web)
    status, headers, body = web("GET", "/api/backup", cookie=cookie)
    assert status == 200 and headers["Content-Disposition"].startswith('attachment; filename="glassos-backup-')
    status, headers, body_zip = web("GET", "/api/backup/composes", cookie=cookie)
    assert status == 200 and headers["Content-Type"] == "application/zip" and body_zip[:2] == b"PK"
    assert web("GET", "/api/backup/composes")[0] == 401
    big = {"backup": json.loads(body), "vulling": "x" * (6 * 1024 * 1024)}
    assert web("POST", "/api/backup/restore", big, cookie=cookie)[0] == 200
    assert web("POST", "/api/power", {"what": "restart"}, cookie=cookie)[0] == 200
    assert ["systemctl", "--no-block", "reboot"] in root.fake.calls
    assert web("POST", "/api/power", {"what": "rm"}, cookie=cookie)[0] == 400


def test_meerdere_mappen_tegelijk_delen(root, monkeypatch):
    monkeypatch.setattr(shares, "chown_tree", lambda *a: None)
    monkeypatch.setattr(shares.pwd, "getpwnam", lambda n: type("U", (), {"pw_uid": 1000, "pw_gid": 1000}))
    for naam in ("Media", "Films"):
        (root.path / "mnt" / naam).mkdir(parents=True)
    shares.save_many(["/mnt/Media", "/mnt/Films"], [], ["job"])
    assert {s["name"] for s in shares.listing()} == {"Media", "Films"}
    # alles of niets: een bestaande naam breekt de hele reeks af
    (root.path / "mnt" / "Nieuw").mkdir()
    with pytest.raises(Fout):
        shares.save_many(["/mnt/Nieuw", "/mnt/Media"], [], ["job"])
    assert {s["name"] for s in shares.listing()} == {"Media", "Films"}
    with pytest.raises(Fout):
        shares.save_many(["/mnt/Nieuw"], [], [])


def test_automatische_veiligheidsupdates(root):
    from glassos.system import packages, settings
    assert settings.current()["security_updates"] is False
    packages.set_auto(True)
    text = (root.path / "etc/apt/apt.conf.d/20auto-upgrades").read_text()
    assert 'Unattended-Upgrade "1"' in text and settings.current()["security_updates"] is True
    packages.set_auto(False)
    assert 'Unattended-Upgrade "0"' in (root.path / "etc/apt/apt.conf.d/20auto-upgrades").read_text()
    assert settings.current()["security_updates"] is False


def test_meldingen_versleuteling_volgens_rfc_8291(root):
    from glassos.system import push
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.derive_private_key(int.from_bytes(push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    body = push.encrypt(b"When I grow up, I want to be a watermelon",
                        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                        "BTBZMqHH6r4Tts7J_aSIgg", private, push.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert push.b64(body) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_meldingen_regels_tegen_een_stortvloed(root):
    from glassos.system import push
    push._seen.clear()
    push._state.update(last=0, check=0)
    t, day, night = 1_000_000, 12, 2
    assert push.pending(["Schijf vol"], t, day, {}) == []                   # eerst moet het 5 minuten duren
    assert push.pending(["Schijf vol"], t + 301, night, {}) == []           # 's nachts niets
    assert push.pending(["Schijf vol"], t + 302, day, {}) == ["Schijf vol"]
    push._state["last"] = t + 302
    assert push.pending(["Schijf vol", "App gestopt"], t + 400, day, {}) == []   # hooguit één per kwartier
    later = t + 302 + 900
    assert push.pending(["Schijf vol", "App gestopt"], later, day, {"Schijf vol": t + 302}) == ["App gestopt"]
    assert push.pending([], later + 10, day, {}) == [] and push._seen == {}  # opgelost: vergeten


def test_meldingen_alleen_naar_pushdiensten(root):
    from glassos.system import push
    for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://evil.example/x", "https://googleapis.com.evil.example/x"):
        with pytest.raises(Fout, match="pushdienst"):
            push.subscribe(bad, "x", "y")
    with pytest.raises(Fout, match="Ongeldige koppeling"):
        push.subscribe("https://fcm.googleapis.com/fcm/send/abc", "kort", "kort")
    ok = push.b64(b"\x04" + bytes(64)), push.b64(bytes(16))
    push.subscribe("https://fcm.googleapis.com/fcm/send/abc", *ok)
    assert push.devices() == 1
    mode = oct((root.path / "var/lib/glassos/push.json").stat().st_mode & 0o777)
    assert mode == "0o600"  # privésleutel en apparaten alleen voor root
    push.unsubscribe("https://fcm.googleapis.com/fcm/send/abc")
    assert push.devices() == 0


def test_appdata_delen_zonder_eigenaar_te_wijzigen(root, monkeypatch):
    from glassos.apps import appdata
    folder = appdata.root()
    (folder / "app").mkdir(parents=True)
    (folder / "app" / "config").write_text("x")
    changed = []
    monkeypatch.setattr(shares, "chown_tree", lambda *a: changed.append(a))
    info = shares.inspect(str(folder).replace(str(root.path), ""), ["job"])
    assert info["warning"] == "" and "appdata" in info["note"]
    shares.save("Appdata", str(folder).replace(str(root.path), ""), [], ["job"], take_ownership=True)
    assert not changed  # de containers werken als root: de eigenaar blijft
    assert "force user = root" in (root.path / "etc/samba/glassos.conf").read_text()


def test_meerdere_shares_met_een_samba_herstart(root, monkeypatch):
    for name in ("A", "B", "C"):
        (root.path / "mnt" / name).mkdir(parents=True)
    monkeypatch.setattr(shares, "chown_tree", lambda *a: None)
    monkeypatch.setattr(shares.pwd, "getpwnam", lambda n: type("U", (), {"pw_uid": 1000, "pw_gid": 1000}))
    calls = []
    real = shares.apply
    monkeypatch.setattr(shares, "apply", lambda s: (calls.append(len(s)), real(s)))
    shares.save_many(["/mnt/A", "/mnt/B", "/mnt/C"], [], ["job"])
    assert calls == [3]
    with pytest.raises(Fout, match="bestaat al"):
        shares.save_many(["/mnt/A"], [], ["job"])
    assert [s["name"] for s in shares.listing()] == ["A", "B", "C"]


def test_appdata_pad_voor_het_deelvenster(root):
    from glassos.apps import appdata
    assert shares.appdata_path() == ""
    appdata.root().mkdir(parents=True)
    assert shares.appdata_path() == "/srv/glassos/appdata"


def test_gebruikerslijst_zonder_programma_accounts(root, monkeypatch):
    from glassos.system import users
    fake = lambda name, uid: type("U", (), {"pw_name": name, "pw_uid": uid, "pw_gecos": name, "pw_dir": "/"})
    monkeypatch.setattr(users.pwd, "getpwall", lambda: [fake("job", 1000), fake("wsdd2", 61184), fake("libvirt-qemu", 64055), fake("nobody", 65534)])
    assert [u["name"] for u in users.listing()] == ["job"]


def test_monitor_routes(web):
    for pad in ("/api/monitor", "/api/monitor/processes", "/api/monitor/history?prefix=cpu"):
        assert web("GET", pad)[0] == 401
    cookie = sign_in(web)
    status, _, body = web("GET", "/api/monitor", cookie=cookie)
    nu = json.loads(body)
    assert status == 200 and nu["cpu"]["count"] >= 1 and nu["mem"]["total"] > 0 and isinstance(nu["status"], list)
    assert nu["info"]["version"] and "spark" in nu and "containers" in nu
    lijst = json.loads(web("GET", "/api/monitor/processes", cookie=cookie)[2])["processes"]
    assert lijst and {"pid", "name", "user", "cpu", "mem", "start"} <= set(lijst[0])
    geschiedenis = json.loads(web("GET", "/api/monitor/history?prefix=cpu%2Cmem", cookie=cookie)[2])
    assert "cpu" in geschiedenis["series"] and geschiedenis["ranges"]["24u"]["points"] == 288


def test_monitor_beeindigen_wordt_gecontroleerd(web):
    cookie = sign_in(web)
    assert web("POST", "/api/monitor/stop", {"pid": 1, "start": 1}, cookie=cookie)[0] == 400
    assert web("POST", "/api/monitor/stop", {"pid": os.getpid(), "start": 1}, cookie=cookie)[0] == 400
    assert web("POST", "/api/monitor/stop", {"pid": "x"}, cookie=cookie)[0] == 400
    assert web("POST", "/api/monitor/stop", {"pid": 2, "start": 1}, origin=False, cookie=cookie)[0] == 403


def test_bestanden_van_de_pagina_worden_niet_opnieuw_verstuurd(web):
    status, headers, body = web("GET", "/js/app.js")
    assert status == 200 and headers["Cache-Control"] == "no-cache" and body
    connection = http.client.HTTPConnection("127.0.0.1", web.port)
    for _ in range(2):                                              # de verbinding blijft bruikbaar na een 304
        connection.request("GET", "/js/app.js", headers={"If-None-Match": headers["ETag"]})
        answer = connection.getresponse()
        assert answer.status == 304 and answer.read() == b""


def test_fout_huidig_wachtwoord_logt_niet_uit(web):
    cookie = sign_in(web)
    status, _, body = web("POST", "/api/password", {"old": "verkeerd", "new": "nieuwwachtwoord"}, cookie=cookie)
    assert status == 400 and "huidige wachtwoord" in json.loads(body)["error"]


def test_uitvoer_van_een_taak_alleen_op_verzoek(web):
    from glassos.core import jobs
    cookie = sign_in(web)
    jobs.start("proef", "Proef", lambda job: job.line("regel 1")).thread.join(5)
    _, _, body = web("GET", "/api/jobs", cookie=cookie)
    assert "regel 1" not in body.decode()
    _, _, body = web("GET", "/api/jobs/output?key=proef", cookie=cookie)
    assert json.loads(body) == {"lines": ["regel 1"]}


def test_mislukte_kopie_laat_geen_half_bestand_achter(root, monkeypatch):
    from glassos.core import paths
    from glassos.system import files
    map_ = paths.p("/mnt/Data")
    (map_ / "doel").mkdir(parents=True)
    (map_ / "film.mkv").write_text("inhoud")

    def vol(source, target, **_):
        open(target, "w").write("half")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(files.shutil, "copy2", vol)
    job = files.paste(["/mnt/Data/film.mkv"], "/mnt/Data/doel", False)
    job.thread.join(5)
    assert job.state == "mislukt" and list((map_ / "doel").iterdir()) == []
    assert (map_ / "film.mkv").read_text() == "inhoud"


def test_dashboard_toont_vastgezette_apps_en_aandacht(web):
    from glassos.apps import store
    from glassos.web import routes_system
    cookie = sign_in(web)
    for name in ("een", "twee"):
        store.save(name, f"services:\n  {name}:\n    image: x\n")
        store.set_meta(name, actief=False)

    def names():
        return [a["name"] for a in json.loads(web("GET", "/api/dashboard", cookie=cookie)[2])["apps"]]
    assert names() == []                                            # alleen wat is vastgezet
    assert web("POST", "/api/apps/twee/pin", {"on": True}, cookie=cookie)[0] == 200
    assert names() == ["twee"]
    web("POST", "/api/apps/twee/pin", {"on": False}, cookie=cookie)
    assert names() == []
    assert web("GET", "/api/attention")[0] == 401
    store.set_meta("een", update=True)
    routes_system._attention["time"] = 0
    items = json.loads(web("GET", "/api/attention", cookie=cookie)[2])["items"]
    assert {"tekst": "Update voor een", "link": "#/apps", "update": True} in items


@pytest.mark.parametrize("mode,klaar", [(0o755, True), (0o555, False)])
def test_eigenaar_aanpassen_haalt_de_melding_weg(web, root, monkeypatch, mode, klaar):
    from glassos.apps import rights, store
    from glassos.core import jobs
    cookie = sign_in(web)
    folder = "/mnt/Data/dossiers"
    owner, real = {"uid": 0, "gid": 0}, rights.os.stat
    fake = lambda p, *a, **k: type("S", (), {"st_uid": owner["uid"], "st_gid": owner["gid"], "st_mode": 0o040000 | mode})() if str(p) == folder else real(p, *a, **k)
    monkeypatch.setattr(rights.os, "stat", fake)
    monkeypatch.setattr(rights, "give", lambda path, uid, gid: owner.update(uid=uid, gid=gid) or 3)
    store.save("box", "services:\n  box:\n    image: x\n")
    store.set_meta("box", actief=False, buiten=[{"pad": folder, "uid": 1000, "gid": 1000}])
    outside = lambda: json.loads(web("GET", "/api/apps", cookie=cookie)[2])["apps"][0]["outside"]
    assert len(outside()) == 1
    assert web("POST", "/api/apps/box/give", {"path": folder}, cookie=cookie)[0] == 200
    job = jobs.get("app:box")
    job.thread.join(10)
    assert (outside() == []) is klaar                               # zonder de app opnieuw te starten
    assert job.view()["status"] == ("klaar" if klaar else "mislukt")
