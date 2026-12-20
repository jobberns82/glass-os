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
        if args[1] == "ps":  # na het ophalen toont docker ps het oude image-ID
            return run.Result(0, original(args).out.replace('"Image":"nginx:latest"', '"Image":"sha256:old"'))
        return original(args)

    monkeypatch.setattr(root.fake, "docker", docker)
    updates.check()
    assert store.meta("web")["update"] and asked == ["nginx:latest", "sha256:old"]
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
    updates.check()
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


def test_automatische_backup_en_terugzetten_uit_schijf(root, monkeypatch):
    from types import SimpleNamespace
    from glassos.apps import backup
    (root.path / "mnt/Backup").mkdir(parents=True)
    with pytest.raises(Fout, match="onder /mnt"):
        backup.set_mount("/etc")
    with pytest.raises(Fout, match="niet aangekoppeld"):
        backup.set_mount("/mnt/Weg")
    assert not backup.due()
    backup.set_mount("/mnt/Backup")
    finish(jobs.get("backup"))
    folder = root.path / "mnt/Backup/glassos-backup"
    today = folder / backup.filename()
    assert today.exists() and oct(today.stat().st_mode & 0o777) == "0o600" and oct(folder.stat().st_mode & 0o777) == "0o700"
    for day in range(1, 10):
        (folder / f"glassos-backup-oud-2020-01-{day:02d}.json").write_text("{}")
    (folder / "iets-anders.json").write_text("{}")
    backup.make()
    names = sorted(p.name for p in folder.iterdir())
    assert len([n for n in names if n.startswith("glassos-backup-")]) == backup.KEEP and "iets-anders.json" in names
    assert today.name in names and "glassos-backup-oud-2020-01-01.json" not in names
    # alleen 's nachts en één per dag
    fake_time = lambda hour: SimpleNamespace(localtime=lambda: SimpleNamespace(tm_hour=hour), strftime=backup.time.strftime, time=backup.time.time)
    monkeypatch.setattr(backup, "time", fake_time(4))
    assert not backup.due()
    today.unlink()
    assert backup.due()
    monkeypatch.setattr(backup, "time", fake_time(2))
    assert not backup.due()
    # zoeken en terugzetten: alleen wat gevonden wordt
    backup.make()
    assert [f["naam"] for f in backup.found()][0] == backup.filename()
    assert backup.restore_file("/mnt/Backup/glassos-backup/" + backup.filename())["skipped"] == []
    with pytest.raises(Fout, match="niet gevonden"):
        backup.restore_file("/etc/passwd")
    with pytest.raises(Fout, match="niet gevonden"):
        backup.restore_file("/mnt/Backup/glassos-backup/../../../etc/passwd")


def test_schijf_niet_aangekoppeld_geen_back_up_op_systeemschijf(root):
    from glassos.apps import backup
    (root.path / "mnt/Backup").mkdir(parents=True)
    backup.set_mount("/mnt/Backup")
    finish(jobs.get("backup"))
    (root.path / "mnt/Backup").rename(root.path / "mnt/Weggehaald")
    with pytest.raises(Fout, match="niet aangekoppeld"):
        backup.make()
    assert not (root.path / "mnt/Backup").exists()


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
