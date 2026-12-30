"""De belangrijkste stromen in een echte browser. GLASSOS_BROWSERS kiest welke."""
import os
import threading
import pytest
from conftest import FIXTURES
from glassos.web import server

playwright = pytest.importorskip("playwright.sync_api")
BROWSERS = os.environ.get("GLASSOS_BROWSERS", "chromium").split()
SNATCH = (FIXTURES / "snatch.yml").read_text()
# vertraging in de browser zelf, zodat typen gewoon doorgaat
SLOW = """const real = window.fetch;
window.fetch = async (url, options) => {
  if (String(url).includes("/api/compose/")) await new Promise((r) => setTimeout(r, 700));
  return real(url, options);
};"""


@pytest.fixture(params=BROWSERS)
def page(request, root):
    httpd = server.create(0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.base = f"http://127.0.0.1:{httpd.server_port}/"
        page.server = root
        yield page
        browser.close()
        httpd.shutdown()
        assert not errors, errors


def sign_in(page):
    page.goto(page.base)
    page.fill("input[name=user]", "job")
    page.fill("input[name=password]", "glassos")
    page.click("button[type=submit]")
    page.get_by_role("button", name="Kiezen").first.click()
    page.wait_for_selector("h1:has-text('Dashboard')")


def paste_new(page, text):
    page.goto(page.base + "#/app")
    page.fill("textarea[name=compose]", text)
    page.wait_for_selector("input[data-key$='|image']")


def field(page, key):
    return page.locator(f"[data-key='{key}']")


def text(page):
    return page.input_value("textarea[name=compose]")


def settle(page):
    page.wait_for_timeout(1500)


def test_plakken_invullen_installeren_bewerken(page):
    sign_in(page)
    paste_new(page, SNATCH)
    page.wait_for_function("document.querySelector('textarea').value.includes('${APPDATA}/sab/config')")
    assert page.input_value("input[name=name]") == "snatch"
    page.click("button:has-text('Installeren')")
    page.wait_for_selector("text=Nog in te vullen")
    field(page, "sabnzbd|volumes|1|host").press_sequentially("sab/incomplete", delay=10)
    page.click("button[role=tab]:has-text('transmission')")
    field(page, "transmission|environment|3|value").press_sequentially("geheim123", delay=10)
    settle(page)
    assert "PASS: geheim123" in text(page) and "TRANSMISSION_PASS=geheim123" in text(page)
    assert "${APPDATA}/sab/incomplete:/incomplete-downloads" in text(page)
    page.click("button:has-text('Installeren')")
    page.wait_for_selector("[data-app=snatch]")
    page.click("[data-app=snatch] [aria-label=Meer]")
    page.click(".menu :text-is('Bewerken')")
    page.wait_for_selector("input[data-key='sabnzbd|ports|0|host']")
    field(page, "sabnzbd|ports|0|host").fill("9999")
    settle(page)
    page.click("button:has-text('Opslaan')")
    page.wait_for_selector("[data-app=snatch]")
    assert '"9999:8080"' in (page.server.path / "var/lib/glassos/apps/snatch/docker-compose.yml").read_text()


def test_typen_met_trage_server(page):
    page.add_init_script(SLOW)
    sign_in(page)
    paste_new(page, SNATCH)
    page.click("button[role=tab]:has-text('transmission')")
    password = field(page, "transmission|environment|3|value")
    password.press_sequentially("wachtwoord", delay=400)
    assert password.input_value() == "wachtwoord"
    assert password.evaluate("e => e === document.activeElement")
    page.wait_for_timeout(2500)
    assert password.input_value() == "wachtwoord" and "PASS: wachtwoord\n" in text(page)
    assert "TRANSMISSION_PASS=wachtwoord\n" in text(page)
    password.fill("")
    page.wait_for_timeout(2500)
    assert "PASS: ${DC_PASS:?Vul DC_PASS in}" in text(page)


def test_nieuwe_rij_tijdens_typen(page):
    page.add_init_script(SLOW)
    sign_in(page)
    paste_new(page, "services:\n  web:\n    image: nginx\n")
    page.click("[aria-label='Poorten: regel toevoegen']")
    host = field(page, "web|ports|0|host")
    host.wait_for()
    host.press_sequentially("7000", delay=400)
    container = field(page, "web|ports|0|container")
    container.press_sequentially("80", delay=400)
    assert container.evaluate("e => e === document.activeElement")
    page.wait_for_timeout(2500)
    assert '- "7000:80"' in text(page) and host.input_value() == "7000"


def test_tekst_ongeldig_houdt_formulier(page):
    sign_in(page)
    paste_new(page, "services:\n  web:\n    image: nginx\n")
    page.fill("textarea[name=compose]", "services:\n  web: [")
    page.wait_for_selector("text=laatste geldige stand")
    assert field(page, "web|image").input_value() == "nginx"


def test_alle_paginas_openen(page):
    sign_in(page)
    for name in ("apps", "schijven", "schijven/sdb", "schijven/sdc", "gebruikers", "shares", "bestanden",
                 "taakbeheer", "monitor", "monitor/taken", "monitor/cpu", "monitor/mem", "monitor/net", "monitor/schijf", "monitor/temp", "monitor/gpu",
                 "monitor/container/bestaat-niet", "updates", "instellingen", "logboek", "dashboard"):
        page.goto(page.base + "#/" + name)
        page.wait_for_selector("main h1")
        page.wait_for_timeout(300)
        assert not page.locator(".toast.error").count(), (name, page.locator(".toast").all_inner_texts())


def test_instellingen_uitgelijnd(page):
    sign_in(page)
    page.goto(page.url.split("#")[0] + "#/instellingen")
    page.wait_for_selector(".card >> nth=5")
    sizes = page.eval_on_selector_all(".card", "els => els.map(e => [e.offsetWidth, e.offsetHeight])")
    assert len({tuple(s) for s in sizes}) == 1
    heights = page.eval_on_selector_all(".card input:not([type=checkbox]), .card select", "els => els.map(e => e.offsetHeight)")
    assert max(heights) - min(heights) <= 1
    with page.expect_download() as download:
        page.get_by_text("Downloaden").click()
    assert download.value.suggested_filename.startswith("glassos-backup-")
    page.get_by_role("button", name="Herstarten").click()
    page.get_by_role("dialog").get_by_role("button", name="Herstarten").click()
    page.wait_for_selector("text=Even geduld")


def test_apptegel(page):
    sign_in(page)
    page.goto(page.url.split("#")[0] + "#/apps")
    page.wait_for_selector(".head a.btn.primary")
    page.wait_for_load_state("networkidle", timeout=2000)
    # Een proeftegel met dezelfde opbouw.
    page.evaluate("""() => document.querySelector('.tiles').innerHTML =
        '<div class="tile glass"><a class="open" href="#"></a>'
        + '<span class="logo" style="width:44px;height:44px"></span>'
        + '<div class="text"><div class="name cut">AppDeck</div><div class="small soft cut">host:5620</div></div>'
        + '<div class="tools"><button>x</button></div></div>'""")
    box = lambda s: page.locator(s).bounding_box()
    tile, logo, name = box(".tile"), box(".tile .logo"), box(".tile .name")
    # horizontaal: logo links, naam ernaast, knoppen rechts
    assert tile["width"] > tile["height"] * 2
    assert abs((logo["y"] + logo["height"] / 2) - (tile["y"] + tile["height"] / 2)) <= 2
    assert name["x"] >= logo["x"] + logo["width"]
    assert box(".tile .tools")["x"] >= name["x"]
    opacity = "e => getComputedStyle(e).opacity"
    page.mouse.move(0, 0)
    page.wait_for_timeout(300)
    assert page.locator(".tile .tools").evaluate(opacity) == "0"
    page.hover(".tile")
    page.wait_for_timeout(300)
    assert page.locator(".tile .tools").evaluate(opacity) == "1"
    # logo en naam openen de app; alleen de knoppen blijven eigen knoppen
    hit = "([x, y]) => document.elementFromPoint(x, y).className"
    middle = lambda b: [b["x"] + b["width"] / 2, b["y"] + b["height"] / 2]
    assert page.evaluate(hit, middle(logo)) == "open"
    assert page.evaluate(hit, middle(name)) == "open"
    assert page.evaluate(hit, middle(box(".tile .tools button"))) != "open"



def test_tegels_slepen(page):
    sign_in(page)
    for name in ("een", "twee", "drie"):
        page.evaluate("""n => fetch('/api/apps', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: n, new: true, text: 'services:\\n  web:\\n    image: nginx\\n'})})""", name)
    page.goto(page.url.split("#")[0] + "#/apps")
    page.wait_for_selector(".tile >> nth=2")
    names = lambda: page.eval_on_selector_all(".tile", "els => els.map(e => e.dataset.app)")
    assert names() == ["drie", "een", "twee"]
    first, last = page.locator(".tile >> nth=0").bounding_box(), page.locator(".tile >> nth=2").bounding_box()
    page.mouse.move(first["x"] + 30, first["y"] + 20)
    page.mouse.down()
    page.mouse.move(first["x"] + 60, first["y"] + 20, steps=3)
    page.mouse.move(last["x"] + last["width"] - 10, last["y"] + 20, steps=10)
    page.mouse.up()
    assert names() == ["een", "twee", "drie"]
    page.wait_for_timeout(500)
    page.reload()
    page.wait_for_selector(".tile >> nth=2")
    assert names() == ["een", "twee", "drie"]
    assert page.url.endswith("#/apps")


def test_mobiel_menu(page):
    page.set_viewport_size({"width": 390, "height": 760})
    sign_in(page)
    page.wait_for_selector(".side .burger")
    assert not page.locator(".side a[data-id=apps]").is_visible()
    page.click(".side .burger")
    assert page.locator(".side a[data-id=apps]").is_visible()
    page.click(".side a[data-id=apps]")
    page.wait_for_selector("h1:has-text('Apps')")
    assert not page.locator(".side a[data-id=apps]").is_visible()
    page.set_viewport_size({"width": 1300, "height": 800})
    assert page.locator(".side a[data-id=apps]").is_visible() and not page.locator(".side .burger").is_visible()


def test_meerdere_mappen_delen(page):
    for naam in ("Media", "Films"):
        (page.server.path / "mnt" / naam).mkdir(parents=True)
    sign_in(page)
    page.goto(page.base + "#/shares")
    page.wait_for_selector("text=Nog geen shares")
    page.click("text=Nieuwe share")
    page.click("text=Meerdere mappen tegelijk")
    page.wait_for_selector("text=Meerdere mappen delen")
    page.wait_for_selector("dialog label.row input[type=checkbox]")
    boxes = page.locator("dialog label.row input[type=checkbox]")
    assert boxes.count() >= 2
    page.screenshot(path="/tmp/meerdere.png")
    assert not page.locator(".toast.error").count()


def test_compose_downloaden_en_slepen(page):
    sign_in(page)
    paste_new(page, "services:\n  web:\n    image: nginx\n")
    page.fill("input[name=name]", "demo")
    page.click("button:has-text('Installeren')")
    page.wait_for_selector("[data-app=demo]")
    # downloaden: via het menu van de tegel
    page.click("[data-app=demo] [aria-label=Meer]")
    with page.expect_download() as download:
        page.click(".menu :text-is('Compose downloaden')")
    assert download.value.suggested_filename == "demo-docker-compose.yml"
    assert "image: nginx" in open(download.value.path()).read()
    page.goto(page.base + "#/app/demo")
    page.wait_for_selector("[aria-label='Compose downloaden']")
    page.screenshot(path="/tmp/editor.png")
    # slepen: een yaml-bestand in een nieuw compose-veld
    page.goto(page.base + "#/app")
    page.wait_for_selector("textarea[name=compose]")
    page.evaluate("""(yaml) => {
      const data = new DataTransfer();
      data.items.add(new File([yaml], "docker-compose.yml", { type: "text/yaml" }));
      document.querySelector("textarea[name=compose]").dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
    }""", "services:\n  web:\n    image: redis\n")
    page.wait_for_selector("input[data-key$='|image']")
    assert "image: redis" in text(page)


def test_nieuwe_functies_in_beeld(page):
    sign_in(page)
    page.goto(page.base + "#/instellingen")
    page.wait_for_selector("text=Docker-images")
    page.wait_for_selector("text=Veiligheidsupdates")
    page.wait_for_selector("text=Meldingen")


def test_fout_in_venster_is_zichtbaar(page):
    sign_in(page)
    page.goto(page.base + "#/gebruikers")
    page.wait_for_selector("main h1")
    page.evaluate("import('/js/core.js').then(m => m.dialog('Proef', m.h('div', {}, 'x'), []))")
    page.wait_for_selector("dialog[open]")
    page.evaluate("import('/js/core.js').then(m => m.toast('Proeffout', 'error'))")
    toast = page.locator(".toast", has_text="Proeffout")
    page.wait_for_timeout(600)
    page.screenshot(path="/tmp/toast.png")
    # De rest van de pagina is tijdens een venster inert; de melding moet dus zelf bovenaan de laag staan.
    assert page.evaluate("document.getElementById('toasts').matches(':popover-open')")
    assert toast.is_visible()


def test_mobiel_geen_overlap_en_geen_lege_ruimte(page):
    page.set_viewport_size({"width": 390, "height": 800})
    sign_in(page)
    page.goto(page.base + "#/schijven")
    page.locator("main a[href*='#/schijven/']").nth(1).click()
    page.wait_for_selector(".rows")
    page.evaluate("""() => { document.querySelector('.rows').innerHTML = `<div class="row stack"><span class="grow"><b>sdd</b><div class="small soft">btrfs · 4 TB · /mnt/Data · 1,2 TB in gebruik · 100.109+ bestanden</div></span><a class="btn">Inhoud</a><button class="btn">Als appdata gebruiken</button><button class="btn">Afkoppelen</button></div>`; }""")
    text, button = page.locator(".row.stack .grow").bounding_box(), page.locator(".row.stack .btn").first.bounding_box()
    assert button["y"] >= text["y"] + text["height"] - 1  # knoppen onder de tekst, niet erdoorheen
    page.goto(page.base + "#/instellingen")
    page.wait_for_selector(".grid.cards .panel")
    heights = page.evaluate("[...document.querySelectorAll('.grid.cards > .panel')].map(p => Math.round(p.getBoundingClientRect().height))")
    assert len(set(heights)) > 1  # elk vak zo hoog als zijn inhoud


def test_monitor_overzicht_en_grafieken(page):
    from glassos.system import monitor
    page.server.fake.containers["web"] = ["nginx", "db"]
    sign_in(page)
    monitor.sample_containers()
    page.goto(page.base + "#/monitor")
    page.wait_for_selector(".mtile")
    assert page.locator(".mtile").count() >= 4 and page.locator(".strip dt").count() >= 6
    assert "bit/s" in page.locator(".mtile", has_text="Netwerk").locator(".big").inner_text()
    maten = page.eval_on_selector_all(".mtile", "els => els.map(e => Math.round(e.getBoundingClientRect().height))")
    assert len(set(maten)) == 1, maten                              # alle tegels even hoog
    page.wait_for_selector(".containers a.mrow")
    assert page.locator(".containers a.mrow").count() == 2
    page.click("a:has-text('Taakbeheer')")
    page.locator(".processes .mrow").nth(2).wait_for()              # kop en minstens twee processen; de eerste meting duurt even
    page.fill("input[type=search]", "zzzzzzzz")
    page.wait_for_selector("text=Geen processen gevonden")
    page.fill("input[type=search]", "")
    page.click("a[title=Terug]")
    page.wait_for_selector(".mtile")
    # Een tegel opent een eigen pagina met grafieken, geen venster.
    page.click(".mtile[href='#/monitor/cpu']")
    page.wait_for_selector(".chart svg")
    assert not page.locator("dialog[open]").count()
    assert page.locator(".charts.cores .chart").count() >= 1
    page.click("button:has-text('1 uur')")
    assert page.locator(".head .segment button.active").inner_text() == "1 uur"
    box = page.locator(".chart .plot").first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(200)
    assert not page.locator(".toast.error").count()
    page.click("a[title=Terug]")
    page.wait_for_selector(".mtile")
    page.click(".containers a.mrow >> nth=0")
    page.wait_for_selector("h1:has-text('web-')")
    assert page.locator(".chart").count() == 4


def test_monitor_past_op_elk_scherm(page):
    sign_in(page)
    for width in (1440, 1100, 390):
        page.set_viewport_size({"width": width, "height": 900})
        for name in ("monitor", "monitor/taken", "monitor/cpu", "monitor/net"):
            page.goto(page.base + "#/" + name)
            page.wait_for_selector("main h1")
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (width, name)


def test_zoeken_naar_updates_laat_geen_melding_staan(page):
    sign_in(page)
    page.goto(page.base + "#/updates")
    page.click("button:has-text('Zoeken')")
    page.wait_for_timeout(4000)
    assert not page.locator("main .panel, main div", has_text="Zoeken naar systeemupdates").count()
    page.goto(page.base + "#/monitor")
    page.click(".health")                                          # niets aan de hand: ook geen leeg vak
    assert page.locator(".mtiles").count() == 1 and not page.locator(".rows:visible:empty").count()


def test_verversen_tijdens_slepen_verdubbelt_geen_tegel(page):
    from glassos.apps import store
    for name in ("een", "twee", "drie"):
        store.save(name, f"services:\n  {name}:\n    image: nginx\n")
    sign_in(page)
    page.goto(page.base + "#/apps")
    page.wait_for_selector(".tile >> nth=2")
    page.wait_for_timeout(800)
    slow = []

    def later(route):                                               # het eerste antwoord komt pas als het slepen bezig is
        slow.append(route) if not slow else route.continue_()
    page.route("**/api/apps", later)
    for _ in range(100):
        if slow:
            break
        page.wait_for_timeout(100)
    first, last = page.locator(".tile >> nth=0").bounding_box(), page.locator(".tile >> nth=2").bounding_box()
    page.mouse.move(first["x"] + 30, first["y"] + 20)
    page.mouse.down()
    page.mouse.move(first["x"] + 60, first["y"] + 20, steps=3)
    store.set_meta("twee", title="Andere naam")                     # er is iets nieuws, dus de pagina wil opnieuw tekenen
    slow[0].continue_()
    page.wait_for_timeout(500)
    page.mouse.move(last["x"] + last["width"] - 10, last["y"] + 20, steps=10)
    page.mouse.up()
    names = page.eval_on_selector_all(".tile", "els => els.map(e => e.dataset.app)")
    assert sorted(names) == ["drie", "een", "twee"], names


def test_verversen_laat_ongewijzigde_tegels_staan(page):
    from glassos.apps import store
    for name in ("een", "twee"):
        store.save(name, f"services:\n  {name}:\n    image: nginx\n")
        store.set_meta(name, vast=True)
    sign_in(page)
    for address, tiles in (("#/apps", ".tile"), ("#/dashboard", ".square")):
        page.goto(page.base + address)
        page.wait_for_selector(f"{tiles} >> nth=1")
        page.eval_on_selector_all(tiles, "els => els.forEach(e => { e.old = true; })")
        store.set_meta("twee", title=f"Nieuw {tiles}")
        page.wait_for_selector(f"{tiles}:has-text('Nieuw {tiles}')", timeout=15000)
        assert page.eval_on_selector_all(tiles, "els => els.map(e => !!e.old)") == [True, False]


def test_app_update_wacht_niet_op_het_systeem(page, monkeypatch):
    """De update staat boven de tegels zodra de registry antwoordt, ook als apt heel traag is."""
    import time
    from glassos.apps import store, updates
    from glassos.system import packages
    monkeypatch.setattr(packages, "upgradable", lambda: time.sleep(15) or [])
    monkeypatch.setattr(updates, "_searched", time.monotonic())
    for name in ("demo", "ander"):
        store.save(name, f"services:\n  {name}:\n    image: nginx\n")
    monkeypatch.setattr(updates, "compare", lambda name: ({"versie": ["1.0.0", "1.1.0"], "nieuw": "x"} if name == "demo" else None, ""))
    sign_in(page)
    page.goto(page.base + "#/apps")
    page.wait_for_selector(".tile")
    assert not page.locator("main .panel").count()                  # zonder updates geen leeg vak
    started = time.monotonic()
    page.click("button:has-text('Updates zoeken')")
    page.wait_for_selector("main .panel .row:has-text('1.0.0 → 1.1.0') button:has-text('Bijwerken')")
    assert time.monotonic() - started < 3
    assert page.locator("main .panel").bounding_box()["y"] < page.locator(".tiles").bounding_box()["y"]


def test_statusbolletje_van_een_app_is_rond(page):
    sign_in(page)
    from glassos.apps import store
    store.save("demo", "services:\n  demo:\n    image: nginx\n")
    page.goto(page.base + "#/apps")
    page.wait_for_selector(".tile .dot")
    box = page.locator(".tile .dot").bounding_box()
    assert abs(box["width"] - box["height"]) < 1, box


def test_nergens_null_of_undefined(page):
    sign_in(page)
    for name in ("dashboard", "monitor", "monitor/taken", "apps", "schijven", "schijven/sdb", "gebruikers", "shares", "updates", "instellingen", "logboek"):
        page.goto(page.base + "#/" + name)
        page.wait_for_selector("main h1")
        page.wait_for_timeout(500)
        words = page.locator("main").inner_text().split()
        assert not {"null", "undefined", "NaN", "[object"} & set(words), name


def test_selectie_blijft_na_mislukte_bestandstaak(page):
    from glassos.core import jobs, paths
    from glassos.core.errors import Fout
    (paths.p("/mnt/Data") / "map").mkdir(parents=True)
    sign_in(page)

    def mislukt(job):
        raise Fout("De schijf is vol")
    jobs.start("bestanden", "Kopiëren", mislukt)
    page.goto(page.base + "#/bestanden/" + "%2Fmnt%2FData")
    page.wait_for_selector("text=De schijf is vol")
    page.check("main input[type=checkbox]")
    page.wait_for_timeout(3500)
    assert page.is_checked("main input[type=checkbox]")
    page.click("text=Sluiten")
    page.wait_for_selector("text=De schijf is vol", state="detached")


def test_keuze_bij_terugdraaien_blijft_staan(page):
    import time
    from glassos.system import selfupdate
    old = list(selfupdate._cache)
    selfupdate._cache[:] = [time.time(), [{"version": v, "notes": "", "url": "", "size": 1} for v in ("0.3.0", "0.2.0", "0.1.0")]]
    try:
        sign_in(page)
        page.goto(page.base + "#/updates")
        page.select_option("select[aria-label='Oudere versie']", "0.1.0")
        page.wait_for_timeout(3800)
        assert page.input_value("select[aria-label='Oudere versie']") == "0.1.0"
    finally:
        selfupdate._cache[:] = old


def test_terminal_sluit_mee_met_de_pagina(page):
    """xterm wordt pas opgehaald als het nodig is, en past in zijn vak."""
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    sign_in(page)
    assert not [u for u in asked if "xterm" in u]
    page.goto(page.base + "#/terminal")
    page.wait_for_selector(".terminal .xterm-screen")
    page.wait_for_timeout(500)
    outer, inner = page.locator(".terminal").first.bounding_box(), page.locator(".xterm-screen").bounding_box()
    assert inner["y"] + inner["height"] <= outer["y"] + outer["height"] + 1


def test_dashboard_vastzetten_en_doorklikken(page):
    from glassos.apps import store
    for name in ("een", "twee"):
        store.save(name, f"services:\n  {name}:\n    image: nginx\n")
    sign_in(page)
    page.goto(page.base + "#/apps")
    page.locator("[data-app=twee] button[title=Meer]").click()
    page.click("text=Op dashboard tonen")
    page.wait_for_selector("text=Staat vast op het dashboard")
    page.goto(page.base + "#/dashboard")
    page.wait_for_selector(".square:has-text('twee')")
    kleur = page.evaluate("""() => { const i = document.querySelector(".square").appendChild(document.createElement("img"));
        i.className = "logo"; const k = getComputedStyle(i).backgroundColor; i.remove(); return k; }""")
    assert kleur == "rgba(0, 0, 0, 0)"                              # geen vlak achter een doorzichtig logo
    assert page.locator(".square").count() == 1
    vak = page.locator(".square").bounding_box()
    assert abs(vak["width"] - vak["height"]) < 1, vak
    page.wait_for_selector("text=Controleren…", state="detached")
    assert page.locator(".banner.warn:visible").count() == 0         # die staan onder Aandacht
    page.click(".stat >> nth=1")
    page.wait_for_selector("h1:has-text('Geheugen')")


def test_melding_als_de_server_wegvalt(page):
    sign_in(page)
    bar = page.locator(".offline")
    assert not bar.is_visible()
    page.route("**/api/dashboard", lambda route: None)                 # een server die uit staat antwoordt niet
    page.wait_for_timeout(5500)
    page.route("**/api/session", lambda route: route.abort())
    page.wait_for_selector(".offline:visible", timeout=20000)
    assert "Geen verbinding met de server" in bar.inner_text() and "Gegevens van" in bar.inner_text()
    page.unroute("**/api/session")
    page.unroute("**/api/dashboard")
    with page.expect_response("**/api/dashboard", timeout=8000):       # de pagina hangt niet op de oude vraag
        page.wait_for_selector(".offline", state="hidden", timeout=8000)


def test_een_gemiste_controle_geeft_geen_melding(page):
    sign_in(page)
    missed = []

    def once(route):
        if missed:
            return route.continue_()
        missed.append(1)
        route.abort()
    page.route("**/api/session", once)
    for _ in range(20):
        page.wait_for_timeout(500)
        assert not page.locator(".offline").is_visible()
    assert missed


def test_kleurthema_kiezen_en_onthouden(page):
    sign_in(page)
    page.goto(page.base + "#/instellingen")
    accent = "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()"
    page.wait_for_selector(".samples button")
    seen = set()
    for mode in ("licht", "donker"):
        page.evaluate("mode => setTheme(mode)", mode)
        for i in range(page.locator(".samples button").count()):
            page.locator(".samples button").nth(i).click()
            seen.add(page.evaluate(accent))
    assert len(seen) == 2 * page.locator(".samples button").count()    # elk thema heeft eigen kleuren in licht en donker
    chosen = page.evaluate(accent)
    page.reload()
    page.wait_for_selector(".samples [aria-pressed=true]:has-text('Koper')")
    assert page.evaluate(accent) == chosen


def test_kleurthema_glas_of_effen(page):
    sign_in(page)
    page.goto(page.base + "#/instellingen")
    look = """() => { const s = getComputedStyle(document.querySelector('.panel.glass'));
        return [s.backdropFilter || s.webkitBackdropFilter, getComputedStyle(document.querySelector('.backdrop')).backgroundImage]; }"""
    page.wait_for_selector(".samples button")
    blur, blobs = page.evaluate(look)
    assert "blur" in blur and "gradient" in blobs                      # glas is de standaard
    page.click(".samples button:has-text('Marine')")
    page.click("[aria-label=Afwerking] button:has-text('Effen')")
    assert page.evaluate(look) == ["none", "none"]
    page.reload()
    page.wait_for_selector("[aria-label=Afwerking] [aria-pressed=true]:has-text('Effen')")
    assert page.evaluate(look) == ["none", "none"]
    assert page.locator(".samples [aria-pressed=true]").inner_text().strip() == "Marine"      # het thema blijft
    page.click("[aria-label=Afwerking] button:has-text('Glas')")
    assert page.evaluate(look) == [blur, page.evaluate("getComputedStyle(document.querySelector('.backdrop')).backgroundImage")] and "blur" in blur
