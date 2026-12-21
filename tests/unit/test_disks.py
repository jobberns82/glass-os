"""Schijfbewerkingen met nagebootste uitvoer."""
import pytest
from conftest import finish
from glassos.core import jobs, run
from glassos.core.errors import Fout
from glassos.disks import fstab, ops


def run_job(work):
    job = finish(jobs.start("schijf", "test", work))
    if job.state == "mislukt":
        raise Fout(job.error)
    return job


def commands(fake, name):
    return [c for c in fake.calls if c[0] == name]


def test_systeemschijf_wordt_geweigerd(root):
    with pytest.raises(Fout, match="systeemschijf"):
        run_job(lambda j: ops.format_disk(j, "/dev/sda", "1234", True))
    assert not commands(root.fake, "wipefs")


def test_verkeerde_code(root):
    with pytest.raises(Fout, match="niet gewist|niets gewist"):
        run_job(lambda j: ops.format_disk(j, "/dev/sdc", "0000", True))
    assert not commands(root.fake, "wipefs")


def test_data_vraagt_aparte_bevestiging(root, monkeypatch):
    monkeypatch.setattr(ops, "peek", lambda p: {"files": 10, "used": 5, "known": True})
    with pytest.raises(Fout, match="Bevestig eerst"):
        run_job(lambda j: ops.format_disk(j, "/dev/sdb", "9F2K", False))
    assert not commands(root.fake, "wipefs")


def test_aangekoppelde_of_gebruikte_schijf_niet(root):
    run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    with pytest.raises(Fout, match="aangekoppeld|gebruikt"):
        run_job(lambda j: ops.format_disk(j, "/dev/sdb", "9F2K", True))


def test_formatteren_in_vaste_volgorde(root):
    run_job(lambda j: ops.format_disk(j, "/dev/sdc", "ABCD", False, [{"label": "Films", "gb": 0}]))
    order = [c[0] for c in root.fake.calls if c[0] in ("wipefs", "parted", "mkfs.ext4", "e2fsck", "mount")]
    order = [c for i, c in enumerate(order) if not i or order[i - 1] != c]
    assert order[-5:] == ["wipefs", "parted", "mkfs.ext4", "e2fsck", "mount"]
    assert "UUID=new-sdc1 /mnt/Films ext4 defaults,nofail" in fstab.read()


def test_fout_stopt_alles(root):
    root.fake.fail["mklabel"] = "parted: kapot"
    with pytest.raises(Fout, match="Partitietabel"):
        run_job(lambda j: ops.format_disk(j, "/dev/sdc", "ABCD", False))
    assert not commands(root.fake, "mkfs.ext4")


def test_bestaande_schijf_met_spatie(root):
    before = len(root.fake.calls)
    run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    assert "UUID=bbbb-media /mnt/Media\\0402 ext4" in fstab.read()
    assert fstab.entries()[-1]["target"] == "/mnt/Media 2"
    done = {c[0] for c in root.fake.calls[before:]}
    assert not done & {"mkfs.ext4", "wipefs", "parted", "chown"}
    assert ["e2fsck", "-n", "/dev/sdb1"] in root.fake.calls


def test_beschadigd_niet_repareren(root, monkeypatch):
    from glassos.core import run
    original = root.fake.run

    def fake(args, **kw):
        return run.Result(4) if args[0] == "e2fsck" else original(args, **kw)

    monkeypatch.setattr(root.fake, "run", fake)
    with pytest.raises(Fout, match="niets gerepareerd"):
        run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    assert "bbbb" not in fstab.read()


def test_mislukte_mount_laat_fstab_heel(root):
    before = fstab.read()
    root.fake.fail["mount /"] = "wrong fs type"
    with pytest.raises(Fout, match="Aankoppelen mislukt"):
        run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    assert fstab.read() == before


def test_foute_fstab_wordt_niet_bewaard(root):
    before = fstab.read()
    root.fake.fail["findmnt"] = "parse error"
    with pytest.raises(Fout, match="niet opgeslagen"):
        fstab.add("x", "/mnt/x", "ext4")
    assert fstab.read() == before


def test_afkoppelen_toont_gebruikers_en_stopt_alleen_die(root):
    from glassos.apps import actions
    run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    finish(actions.save("films", "services:\n  a:\n    image: x\n    volumes:\n      - \"/mnt/Media 2:/f\"\n", {}, True))
    finish(actions.save("other", "services:\n  a:\n    image: x\n", {}, True))
    with pytest.raises(Fout, match="films"):
        run_job(lambda j: ops.unmount(j, "/mnt/Media 2"))
    root.fake.calls.clear()
    run_job(lambda j: ops.unmount(j, "/mnt/Media 2", True))
    stopped = [c for c in root.fake.calls if "stop" in c]
    assert len(stopped) == 1 and "films" in stopped[0]
    assert "bbbb" not in fstab.read()
    umount = [c for c in root.fake.calls if c[0] == "umount"]
    assert umount and "-l" not in umount[0] and "-f" not in umount[0]


def test_appdata_wisselen_verplaatst_niets(root):
    from glassos.apps import actions, appdata, store as apps
    from glassos.web import routes_disks
    finish(actions.save("web", "services:\n  a:\n    image: x\n", {}, True))
    old = apps.meta("web")["appdata"]
    run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    routes_disks.choose(type("R", (), {"text": lambda self, k: "/mnt/Media 2"})())
    assert apps.meta("web")["appdata"] == old
    assert appdata.root() == root.path / "mnt/Media 2/appdata"
    assert "mnt-Media 2.mount" in (root.path / "etc/systemd/system/docker.service.d/glassos.conf").read_text()


def test_partitiecontrole():
    with pytest.raises(Fout):
        ops.plan([{"label": "a", "gb": 0}, {"label": "b", "gb": 5}])
    with pytest.raises(Fout):
        ops.plan([{"label": "a;rm", "gb": 0}])


def test_niet_netjes_afgekoppeld_vraagt_eerst(root, monkeypatch):
    from glassos.core import run
    original = root.fake.run

    def fake(args, **kw):
        return run.Result(0, "Filesystem features: needs_recovery") if args[0] == "dumpe2fs" else original(args, **kw)

    monkeypatch.setattr(root.fake, "run", fake)
    with pytest.raises(Fout, match="niet netjes"):
        run_job(lambda j: ops.mount(j, "/dev/sdb1"))
    run_job(lambda j: ops.mount(j, "/dev/sdb1", journal=True))
    assert "bbbb-media" in fstab.read()


def test_naam_van_afwezige_schijf_blijft_gereserveerd(root):
    fstab.add("weg-1234", "/mnt/Films", "ext4")  # schijf zit niet aangesloten, map is leeg
    with pytest.raises(Fout, match="al in gebruik"):
        run_job(lambda j: ops.mount(j, "/dev/sdb1", "Films"))
    run_job(lambda j: ops.format_disk(j, "/dev/sdc", "ABCD", False, [{"label": "Films", "gb": 0}]))
    assert "UUID=new-sdc1 /mnt/Films\\0402 ext4" in fstab.read()


def test_schijf_laten_slapen(root):
    from glassos.disks import info, sleep
    media = info.disk("/dev/sdb")
    assert sleep.view(info.disk("/dev/sda")) == {"mogelijk": False}  # systeemschijf
    assert sleep.view(media)["mogelijk"] and sleep.view(media)["minuten"] == 0
    with pytest.raises(Fout, match="vaste tijden"):
        sleep.choose("/dev/sdb", 7)
    with pytest.raises(Fout, match="niet worden laten slapen"):
        sleep.choose("/dev/sda", 10)
    sleep.choose("/dev/sdb", 10)
    assert ["hdparm", "-S", "120", "/dev/sdb"] in root.fake.calls
    assert sleep.view(media)["minuten"] == 10
    assert [sleep.code(m) for m in (5, 20, 30, 60, 0)] == [60, 240, 241, 242, 0]
    # na een herstart terugzetten, maar een slapende schijf niet wakker maken
    sleep._applied.clear()
    root.fake.calls.clear()
    root.fake.drive_state = "standby"
    sleep.keep()
    assert not any(c[:2] == ["hdparm", "-S"] for c in root.fake.calls)
    root.fake.drive_state = "active/idle"
    sleep.keep()
    assert ["hdparm", "-S", "120", "/dev/sdb"] in root.fake.calls
    root.fake.calls.clear()
    sleep.keep()  # al ingesteld: niets opnieuw
    assert not any(c[:2] == ["hdparm", "-S"] for c in root.fake.calls)


def test_smart_maakt_slapende_schijf_niet_wakker(root):
    import json as _json
    from glassos.disks import smart
    smart._cache.clear()
    seen = []

    def fake_run(args, **kw):
        seen.append(args)
        return run.Result(2, _json.dumps({"smartctl": {"messages": [{"string": "Device is in STANDBY mode, exit(2)"}]}}))

    original = root.fake.run
    root.fake.run = lambda args, **kw: fake_run(args) if args[0] == "smartctl" else original(args, **kw)
    state = smart.read("/dev/sdb", 0)
    assert "-n" in seen[0] and "standby" in seen[0]
    assert state["slaapt"] is True and not state["ondersteund"]
