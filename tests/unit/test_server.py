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
