"""Elke situatie uit hoofdstuk 7, met tijdelijke mappen."""
import os
import pytest
from glassos.apps import rights


@pytest.fixture
def owners(monkeypatch):
    """Nagebootste eigenaren: alles begint als root."""
    table = {}
    real = os.lstat

    def lstat(path, *a, **k):
        info = real(path, *a, **k)
        uid, gid = table.get(os.fspath(path), (0, 0))
        return os.stat_result((info.st_mode, info.st_ino, info.st_dev, info.st_nlink, uid, gid,
                               info.st_size, info.st_atime, info.st_mtime, info.st_ctime))

    monkeypatch.setattr(os, "lstat", lstat)
    monkeypatch.setattr(rights, "chown", lambda p, u, g: table.__setitem__(os.fspath(p), (u, g)))
    return table


def compose(env="", volume="${APPDATA}/a/config:/config", extra=""):
    return f"services:\n  a:\n    image: x\n{extra}{env}    volumes:\n      - {volume}\n"


PUID = "    environment:\n      - PUID={}\n      - PGID={}\n"


def apply(text, tmp_path, env=None, **kw):
    base = tmp_path / "appdata"
    return rights.apply(text, {"APPDATA": str(base), **(env or {})}, base, **kw)


def test_nieuwe_map_krijgt_puid(tmp_path, owners):
    apply(compose(PUID.format(1000, 1000)), tmp_path)
    for folder in ("appdata/a", "appdata/a/config"):
        assert (tmp_path / folder).is_dir() and owners[str(tmp_path / folder)] == (1000, 1000)


def test_map_van_root_inclusief_bestanden(tmp_path, owners):
    folder = tmp_path / "appdata/a/config"
    folder.mkdir(parents=True)
    (folder / "db").write_text("x")
    changed, notes, _ = apply(compose(PUID.format(1000, 1000)), tmp_path)
    assert changed == 2 and not notes and owners[str(folder / "db")] == (1000, 1000)
    assert str(tmp_path / "appdata") not in owners


def test_eigen_waarden(tmp_path, owners):
    apply(compose(PUID.format(1234, 100)), tmp_path)
    assert owners[str(tmp_path / "appdata/a/config")] == (1234, 100)


def test_zonder_puid_niet_aanraken(tmp_path, owners):
    (tmp_path / "appdata/a/config").mkdir(parents=True)
    changed, _, _ = apply(compose(), tmp_path)
    assert changed == 0 and not owners


def test_nieuwe_map_voor_image_met_eigen_gebruiker(tmp_path, owners):
    apply(compose(), tmp_path, image_user=lambda image: "472")
    assert owners[str(tmp_path / "appdata/a/config")] == (472, 472)


@pytest.mark.parametrize("env,expected", [({}, 1000), ({"PUID": "55"}, 55)])
def test_puid_uit_variabele(tmp_path, owners, env, expected):
    apply(compose(PUID.format("${PUID:-1000}", "${PGID:-1000}")), tmp_path, env)
    assert owners[str(tmp_path / "appdata/a/config")][0] == expected


def test_leeg_is_1000(tmp_path, owners):
    apply(compose(PUID.format("", "")), tmp_path)
    assert owners[str(tmp_path / "appdata/a/config")] == (1000, 1000)


def test_buiten_appdata_blijft(tmp_path, owners):
    films = tmp_path / "films"
    films.mkdir(mode=0o755)
    os.chown(films, 0, 0) if os.getuid() == 0 else None
    changed, _, outside = apply(compose(PUID.format(1000, 1000), f"{films}:/films"), tmp_path)
    assert changed == 0 and str(films) not in owners and outside[0]["pad"] == str(films)


def test_snelkoppeling_naar_buiten(tmp_path, owners):
    secret = tmp_path / "films"
    secret.mkdir()
    (tmp_path / "appdata/a").mkdir(parents=True)
    (tmp_path / "appdata/a/config").symlink_to(secret)
    changed, _, outside = apply(compose(PUID.format(1000, 1000)), tmp_path)
    assert str(secret) not in owners and outside


def test_snelkoppeling_binnen_map_wordt_niet_gevolgd(tmp_path, owners):
    secret = tmp_path / "films"
    secret.mkdir()
    (secret / "film").write_text("x")
    folder = tmp_path / "appdata/a/config"
    folder.mkdir(parents=True)
    (folder / "link").symlink_to(secret)
    apply(compose(PUID.format(1000, 1000)), tmp_path)
    assert str(secret) not in owners and str(secret / "film") not in owners


def test_alles_goed_niets_aanpassen(tmp_path, owners):
    apply(compose(PUID.format(1000, 1000)), tmp_path)
    assert apply(compose(PUID.format(1000, 1000)), tmp_path)[0] == 0


def test_lukt_niet_app_start_toch(tmp_path, monkeypatch):
    def fail(*a):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(rights, "chown", fail)
    changed, notes, _ = apply(compose(PUID.format(1000, 1000)), tmp_path)
    assert "ext4" in notes[0]


def test_hele_appdata_als_volume_raakt_andere_apps_niet(tmp_path, owners):
    (tmp_path / "appdata/other").mkdir(parents=True)
    apply(compose(PUID.format(1000, 1000), "${APPDATA}:/all"), tmp_path)
    assert not owners


def test_ontbrekende_map_buiten_appdata_krijgt_puid(tmp_path, owners):
    (tmp_path / "srv").mkdir()
    new = tmp_path / "srv/downloads/x"
    apply(compose(PUID.format(1000, 1000), f"{new}:/d"), tmp_path, bases=[str(tmp_path / "srv")])
    assert owners[str(new)] == (1000, 1000) and str(tmp_path / "srv") not in owners


def test_bestand_dat_tijdens_het_werk_verdwijnt(tmp_path, monkeypatch):
    """Een draaiende app ruimt zijn eigen tijdelijke bestanden op; dat is geen fout."""
    import os
    from glassos.apps import rights
    (tmp_path / "blijft").write_text("x")
    (tmp_path / "weg").write_text("x")
    gezet = []

    def chown(path, uid, gid):
        gezet.append(os.path.basename(path))
        if (tmp_path / "weg").exists():
            (tmp_path / "weg").unlink()
    monkeypatch.setattr(rights, "chown", chown)
    rights._fix(str(tmp_path), 4242, 4242, set())
    assert "blijft" in gezet and "weg" not in gezet

