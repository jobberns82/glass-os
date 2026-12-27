"""Bijwerken en terugdraaien, met nagebootste GitHub en systemd."""
import json
import pytest
from glassos.core import paths, store
from glassos.core.errors import Fout
from glassos.system import selfupdate


@pytest.fixture
def github(root, monkeypatch):
    def release(v):
        name = f"glassos_{v}_all.deb"
        url = f"https://github.com/{selfupdate.REPO}/releases/download/v{v}/{name}"
        return {"tag_name": f"v{v}", "body": f"Notities {v}", "assets": [{"name": name, "browser_download_url": url}]}

    data = [release(v) for v in ("1.0.0", "1.2.0", "1.1.0")]
    monkeypatch.setattr(selfupdate, "fetch", lambda url: json.dumps(data).encode() if "api." in url else b"!<arch>\nx")
    monkeypatch.setattr(paths, "version", lambda: "1.1.0")
    selfupdate._cache[:] = [0, []]
    selfupdate._failed[:] = [0]
    return root


def started(root):
    return [c for c in root.fake.calls if c[0] == "systemd-run"]


def test_bijwerken_bewaart_vorige(github):
    assert selfupdate.state()["new"]["version"] == "1.2.0"
    selfupdate.install("1.2.0")
    assert store.config()["vorige_versie"] == "1.1.0"
    assert (paths.packages() / "glassos_1.1.0_all.deb").is_file()
    command = started(github)[0]
    assert command[-2].endswith("update.sh") and command[-1].endswith("glassos_1.2.0_all.deb")


def test_terugdraaien(github, monkeypatch):
    store.set_config(vorige_versie="1.0.0")
    selfupdate.rollback()
    assert started(github)[0][-1].endswith("glassos_1.0.0_all.deb")


def test_vorig_pakket_weg_kiest_uit_github(github):
    assert selfupdate.state()["older"] == ["1.0.0"]
    selfupdate.rollback("1.0.0")
    assert started(github)


def test_ongeldige_versie(github):
    for bad in ("9.9.9", "../../x", "1.0.0; reboot"):
        with pytest.raises(Fout):
            selfupdate.rollback(bad)
    assert not started(github)


def test_updatescript_gebruikt_apt_get():
    script = (paths.CODE / "packaging/update.sh").read_text()
    assert "apt-get install -y --allow-downgrades" in script and "dpkg -i" not in script


def test_afgebroken_download_wordt_geweigerd(root, monkeypatch):
    name = "glassos_1.2.0_all.deb"
    url = f"https://github.com/{selfupdate.REPO}/releases/download/v1.2.0/{name}"
    data = [{"tag_name": "v1.2.0", "body": "", "assets": [{"name": name, "browser_download_url": url, "size": 5000}]}]
    monkeypatch.setattr(selfupdate, "fetch", lambda u: json.dumps(data).encode() if "api." in u else b"!<arch>\nafgebroken")
    monkeypatch.setattr(paths, "version", lambda: "1.1.0")
    selfupdate._cache[:] = [0, []]
    selfupdate._failed[:] = [0]
    with pytest.raises(Fout, match="beschadigd"):
        selfupdate.download("1.2.0")
    assert not (paths.packages() / name).exists()


def test_kapotte_app_breekt_updatecontrole_niet_af(root, monkeypatch):
    from glassos.apps import updates
    seen = []
    monkeypatch.setattr(updates.store, "names", lambda: ["a", "b", "c"])

    def check_one(name, job):
        seen.append(name)
        if name == "b":
            raise RuntimeError("kapot")

    monkeypatch.setattr(updates, "_ask", check_one)
    updates.pull(updates.ask())
    assert sorted(seen) == ["a", "b", "c"]
