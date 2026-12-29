"""Wat er gebeurt als iets stuk is: volle schijf, beschadigd bestand, programma dat hangt."""
import time
import pytest
from conftest import finish
from glassos import __main__ as main
from glassos.apps import store as apps
from glassos.core import jobs, log, paths, run, store
from glassos.core.errors import Fout
from glassos.disks import ops
from glassos.system import shares
from glassos.web import server


def test_logboek_niet_te_schrijven_houdt_niets_tegen(root, monkeypatch):
    monkeypatch.setattr(paths, "data", lambda: paths.p("/etc/fstab/kan-niet"))
    log.error("fout", "volle schijf")
    assert finish(jobs.start("test", "Iets doen", lambda job: None)).state == "klaar"


def test_beschadigd_bestand_wordt_niet_overschreven(root):
    store.set_config(appdata_mount="/mnt/Data")
    config = paths.etc() / "config.json"
    config.write_text('{"appdata_mount": "/mn')
    with pytest.raises(Fout, match="beschadigd"):
        store.set_config(slaap={})
    assert config.read_text() == '{"appdata_mount": "/mn'

    apps.save("web", "services: {}")
    (apps.folder("web") / "app.json").write_text("{")
    with pytest.raises(Fout, match="beschadigd"):
        apps.set_meta("web", update=True)

    (paths.etc() / "shares.json").write_text("[{")
    with pytest.raises(Fout, match="beschadigd"):
        shares.delete("Films")                                      # anders zouden alle shares verdwijnen


def test_mislukt_schrijven_laat_het_oude_bestand_staan(root, monkeypatch):
    store.set_config(a=1)

    def vol(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(store.os, "fsync", vol)
    with pytest.raises(OSError):
        store.set_config(a=2)
    assert store.config() == {"a": 1} and not list(paths.etc().glob(".tmp-*"))


def test_bewaking_gaat_door_na_een_fout(root):
    done = []

    def kapot():
        raise ValueError("stuk")

    def goed():
        done.append(1)
    before = len(log.read())
    for _ in range(3):
        main.round_trip((kapot, goed))
    assert len(done) == 3 and len(log.read()) == before + 1          # dezelfde fout komt één keer in het logboek


def test_programma_dat_hangt_wordt_gestopt():
    lines, started = [], time.monotonic()
    code = run.Runner().stream(["sh", "-c", "echo begin; sleep 60 & sleep 60"], lines.append, timeout=1)
    assert time.monotonic() - started < 10 and code != 0
    assert lines == ["begin", "sh duurde te lang en is gestopt"]
    assert run.Runner().stream(["true"], lines.append, timeout=5) == 0


@pytest.mark.parametrize("koekjes", ['voorkeur={"a":1}; glassos=TOK', "naam@x=1; glassos=TOK", "x=een twee;glassos=TOK", "glassos=TOK; k=[1]"])
def test_koekje_van_een_andere_app_stoort_niet(koekjes):
    handler = server.Handler.__new__(server.Handler)
    handler.headers = {"Cookie": koekjes}
    assert handler.token() == "TOK"


def test_afgekeurde_samba_instellingen_blijven_niet_staan(root):
    (paths.p("/mnt/Data/Films")).mkdir(parents=True)
    shares.save("Films", "/mnt/Data/Films", ["job"], [])
    conf = paths.p("/etc/samba/glassos.conf")
    good = conf.read_text()
    root.fake.fail["testparm"] = "fout"
    with pytest.raises(Fout, match="Samba keurt"):
        shares.save("Films 2", "/mnt/Data/Films", ["job"], [])
    assert conf.read_text() == good


def test_controle_die_niet_klaar_komt_heet_geen_kapotte_schijf(root, monkeypatch):
    real = root.fake.run
    monkeypatch.setattr(root.fake, "run", lambda args, **k: run.Result(124, "", "e2fsck reageerde niet op tijd") if args[0] == "e2fsck" else real(args, **k))
    job = finish(jobs.start("schijf", "test", lambda j: ops.mount(j, "/dev/sdb1")))
    assert job.state == "mislukt" and "niet op tijd" in job.error
