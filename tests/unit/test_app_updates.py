"""App-updates: zoeken, bijwerken en automatisch bijwerken."""
import json
import threading
import time

import pytest
from conftest import finish
from glassos.apps import actions, registry, store, updates
from glassos.core import jobs, log
from glassos.core.errors import Fout
from glassos.system import selfupdate

OLD, NEW = "sha256:oud", "sha256:nieuw"


@pytest.fixture
def apps(root, monkeypatch):
    """Installeert apps van één of meer diensten; elke dienst draait een eigen image. `remote` is wat de registry heeft."""
    remote = {}
    updates._waiting.clear()

    def fetch(url, method="GET", token=""):
        image = url.split("/v2/library/")[1].split("/")[0]
        answer = remote.get(image, OLD)
        if isinstance(answer, Exception):
            raise answer
        if method == "HEAD":
            return 200, {"docker-content-digest": answer}, b""
        if "/manifests/" in url:
            return 200, {}, json.dumps({"config": {"digest": "sha256:cfg"}}).encode()
        return 200, {}, json.dumps({"config": {"Labels": {updates.VERSION_LABEL: "1.2.0"}}}).encode()

    monkeypatch.setattr(registry, "fetch", fetch)

    def install(name, *services, **meta):
        services = services or (name,)
        text = "services:\n" + "".join(f"  {s}:\n    image: {s}\n" for s in services)
        for s in services:
            root.fake.running.setdefault(s, (s, [OLD], "1.1.0"))
        finish(actions.save(name, text, meta, True))

    install.remote, install.fake = remote, root.fake
    return install


def search():
    updates.search()
    finish(jobs.get("zoeken-apps"))
    if jobs.get("bijwerken-apps"):
        finish(jobs.get("bijwerken-apps"))


def composes(fake, word):
    return [" ".join(c[c.index("-p") + 1:]) for c in fake.calls if c[:2] == ["docker", "compose"] and word in c]


def test_update_gevonden_zonder_iets_op_te_halen(apps):
    apps("web")
    apps.remote["web"] = NEW
    apps.fake.calls.clear()
    search()
    meta = store.meta("web")
    assert meta["update"] and meta["versie"] == ["1.1.0", "1.2.0"] and meta["nieuw"] == NEW
    assert not apps.fake.calls  # alleen vragen, geen enkel commando uitgevoerd


def test_actueel(apps):
    apps("web")
    search()
    assert store.meta("web")["update"] is False and store.meta("web")["controle"] == ""


def test_storing_is_geen_actueel(apps, monkeypatch):
    """Registry of Docker weg: wat bekend was blijft staan, met de reden erbij."""
    apps("web")
    apps.remote["web"] = NEW
    search()
    apps.remote["web"] = registry.Onbereikbaar("geen verbinding met registry")
    search()
    assert store.meta("web")["update"] and "geen verbinding" in store.meta("web")["controle"]

    def weg(path):
        raise Fout("Docker antwoordt niet")
    monkeypatch.setattr(apps.fake, "api", weg)
    search()
    assert store.meta("web")["update"] and store.meta("web")["controle"] == "Docker antwoordt niet"


def test_image_verdwenen_terwijl_de_app_draait(apps, monkeypatch):
    """Docker 29: na het verschuiven van de tag is het oude image niet meer op te vragen; het ID is dan de digest."""
    apps("web")
    apps.remote["web"] = NEW
    original = apps.fake.api

    def api(path):
        if path.startswith("/images/"):
            raise Fout("Docker gaf een fout (404)", 404)
        return original(path)

    monkeypatch.setattr(apps.fake, "api", api)
    search()
    assert store.meta("web")["update"] and store.meta("web")["versie"] == ["1.1.0", "1.2.0"]
    apps.remote["web"] = "sha256:web"                   # gelijk aan het ID van wat er draait
    search()
    assert store.meta("web")["update"] is False


def test_reden_verdwijnt_en_staat_maar_een_keer_in_het_logboek(apps):
    apps("web")
    apps.remote["web"] = registry.Onbereikbaar("geen verbinding met registry")
    search()
    search()
    assert sum("niet te controleren" in e["tekst"] for e in log.read()) == 1
    apps.remote["web"] = OLD
    search()
    assert store.meta("web")["controle"] == ""


def test_een_dienst_onbereikbaar_verbergt_de_update_van_een_andere_niet(apps):
    apps("foto", "db", "server")
    apps.remote.update(db=registry.Onbereikbaar("weg"), server=NEW)
    search()
    assert store.meta("foto")["update"] and store.meta("foto")["controle"] == "weg"


def test_lokaal_gebouwd_of_vastgezet_geeft_geen_update_en_geen_melding(apps):
    apps.fake.running.update(eigen=("eigen", [], ""), vast=("vast@" + OLD, [OLD], ""))
    apps("eigen")
    apps("vast")
    apps.remote.update(eigen=NEW, vast=NEW)
    search()
    for name in ("eigen", "vast"):
        assert store.meta(name)["update"] is False and store.meta(name)["controle"] == ""


def test_een_kapotte_app_houdt_de_rest_niet_tegen(apps, monkeypatch):
    apps("a")
    apps("b")
    apps.remote["b"] = NEW
    original = updates.compare
    monkeypatch.setattr(updates, "compare", lambda name: original(name) if name == "b" else 1 / 0)
    search()
    assert store.meta("b")["update"] and store.meta("a")["controle"] == "onverwacht antwoord"


def test_uitslag_van_voor_het_bijwerken_telt_niet_meer(apps, monkeypatch):
    """De gebruiker werkt bij terwijl er wordt gezocht: de oude uitslag mag de update niet terugzetten."""
    apps("web")
    apps.remote["web"] = NEW
    original = updates.compare

    def compare(name):
        found = original(name)
        finish(actions.action(name, "update"))
        return found

    monkeypatch.setattr(updates, "compare", compare)
    updates.check("web")
    assert store.meta("web")["update"] is False


def test_alles_bijwerken_gaat_een_voor_een_en_gaat_door_na_een_fout(apps, monkeypatch):
    for name in ("a", "b", "c"):
        apps(name)
        apps.remote[name] = NEW
    search()
    now, most, order, original = [], [], [], actions.up

    def up(job, name, pull=False):
        now.append(name)
        most.append(len(now))
        order.append(name)
        time.sleep(0.05)
        now.remove(name)
        if name == "a":
            raise Fout("ophalen mislukt")
        original(job, name, pull)

    monkeypatch.setattr(actions, "up", up)
    updates.update_all()
    finish(jobs.get("bijwerken-apps"))
    assert order == ["a", "b", "c"] and max(most) == 1
    assert [store.meta(n)["update"] for n in "abc"] == [True, False, False]
    assert not updates.waiting()


def test_wachtrij_is_zichtbaar(apps, monkeypatch):
    for name in ("a", "b"):
        apps(name)
        apps.remote[name] = NEW
    search()
    started, go = threading.Event(), threading.Event()
    monkeypatch.setattr(actions, "up", lambda job, name, pull=False: (started.set(), go.wait(20)))
    updates.update_all()
    assert started.wait(10) and updates.waiting() == ["b"]
    with pytest.raises(Fout):
        updates.update_all()  # er loopt al een ronde
    go.set()
    finish(jobs.get("bijwerken-apps"))


def test_automatisch_bijwerken(apps):
    apps("web", auto=True)
    apps("hand")
    apps.remote.update(web=NEW, hand=NEW)
    search()
    assert store.meta("web")["update"] is False and store.meta("hand")["update"] is True


def test_mislukte_automatische_update_wordt_niet_elk_uur_herhaald(apps, monkeypatch):
    apps("web", auto=True)
    apps.remote["web"] = NEW
    apps.fake.fail["pull --ignore-buildable"] = "no such host"
    tried = lambda: len(composes(apps.fake, "pull"))
    before = tried()
    search()
    search()
    assert tried() == before + 1 and store.meta("web")["update"]
    apps.remote["web"] = "sha256:nog-nieuwer"           # een nieuwe versie krijgt wel meteen een kans
    search()
    assert tried() == before + 2
    old = store.meta("web")["geprobeerd"]
    store.set_meta("web", geprobeerd={**old, "tijd": time.time() - updates.RETRY_AUTO - 1})
    search()                                            # en na een dag nog eens
    assert tried() == before + 3


def test_bijwerken_van_een_app_die_uit_staat_zet_hem_niet_aan(apps):
    apps("web", auto=True)
    finish(actions.action("web", "stop"))
    apps.remote["web"] = NEW
    search()
    assert store.meta("web")["update"]                  # automatisch slaat een app die uit staat over
    apps.fake.calls.clear()
    updates.update_all()
    finish(jobs.get("bijwerken-apps"))
    assert [c.split("yml ")[1] for c in composes(apps.fake, "up")] == ["up --no-start --remove-orphans"]
    assert store.meta("web")["actief"] is False and store.meta("web")["update"] is False


def test_alleen_starten_wist_een_bekende_update_niet(apps):
    apps("web")
    apps.remote["web"] = NEW
    search()
    finish(actions.action("web", "start"))
    assert store.meta("web")["update"]


def test_zoeken_elk_uur(monkeypatch):
    asked, clock = [], [1000.0]
    monkeypatch.setattr(updates, "search", lambda: asked.append(clock[0]))
    monkeypatch.setattr(updates.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(updates, "_next_check", 1120.0)
    for clock[0] in range(1000, 9000, 20):
        updates.tick()
    assert asked == [1120, 4720, 8320]


def test_glassos_werkt_zichzelf_niet_bij_terwijl_een_app_bezig_is(root):
    go = threading.Event()
    job = jobs.start("app:web", "web bijwerken", lambda job: go.wait(20))
    with pytest.raises(Fout, match="nog een app bezig"):
        selfupdate.install("9.9.9")
    go.set()
    finish(job)


def test_overzicht_voor_de_pagina_apps(apps):
    from glassos.web import routes_apps
    apps("web", title="Web")
    apps("prive", title="Privé")
    apps.remote.update(web=NEW, prive=registry.Onbereikbaar("geen toegang, mogelijk een privé-image"))
    search()
    data = routes_apps.apps(None)
    found = {a["name"]: a for a in data["apps"]}
    assert found["web"]["update"] and found["web"]["versie"] == ["1.1.0", "1.2.0"]
    assert not found["prive"]["update"] and found["prive"]["controle"] == "geen toegang, mogelijk een privé-image"
    assert data["wacht"] == [] and data["zoekt"] is False


def test_openen_van_de_pagina_zoekt_niet_steeds_opnieuw(apps, monkeypatch):
    started = []
    monkeypatch.setattr(updates.jobs, "start", lambda *a, **k: started.append(a[0]))
    monkeypatch.setattr(updates, "_searched", None)
    updates.search(only_if_old=True)
    updates.search(only_if_old=True)                    # net gezocht: niet nog eens
    assert len(started) == 1
    updates.search()                                    # de knop zoekt altijd
    assert len(started) == 2
    monkeypatch.setattr(updates, "_searched", updates.time.monotonic() - updates.RECENT - 1)
    updates.search(only_if_old=True)
    assert len(started) == 3

