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
                 "taakbeheer", "updates", "instellingen", "logboek", "dashboard"):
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
    heights = page.eval_on_selector_all(".card input, .card select", "els => els.map(e => e.offsetHeight)")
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
    # Een proeftegel met dezelfde opbouw, met een update.
    page.evaluate("""() => document.querySelector('.tiles').innerHTML =
        '<div class="tile glass"><a class="open" href="#"></a>'
        + '<span class="logo" style="width:44px;height:44px"></span><button class="badge"></button>'
        + '<div class="text"><div class="name cut">AppDeck</div><div class="small soft cut">host:5620</div></div>'
        + '<div class="tools"><button>x</button></div></div>'""")
    box = lambda s: page.locator(s).bounding_box()
    tile, logo, name, badge = box(".tile"), box(".tile .logo"), box(".tile .name"), box(".tile .badge")
    # horizontaal: logo links, naam ernaast, knoppen rechts
    assert tile["width"] > tile["height"] * 2
    assert abs((logo["y"] + logo["height"] / 2) - (tile["y"] + tile["height"] / 2)) <= 2
    assert name["x"] >= logo["x"] + logo["width"]
    assert box(".tile .tools")["x"] >= name["x"]
    # het update-rondje zit binnen de tegel, in de rechterbovenhoek
    assert 0 < tile["x"] + tile["width"] - (badge["x"] + badge["width"]) <= 10
    assert 0 < badge["y"] - tile["y"] <= 10
    opacity = "e => getComputedStyle(e).opacity"
    page.mouse.move(0, 0)
    page.wait_for_timeout(300)
    assert page.locator(".tile .tools").evaluate(opacity) == "0"
    page.hover(".tile")
    page.wait_for_timeout(300)
    assert page.locator(".tile .tools").evaluate(opacity) == "1"
    # logo en naam openen de app; het update-rondje en de knoppen blijven eigen knoppen
    hit = "([x, y]) => document.elementFromPoint(x, y).className"
    middle = lambda b: [b["x"] + b["width"] / 2, b["y"] + b["height"] / 2]
    assert page.evaluate(hit, middle(logo)) == "open"
    assert page.evaluate(hit, middle(name)) == "open"
    assert page.evaluate(hit, middle(badge)) == "badge"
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


def test_machine_maken(page, tmp_path):
    sign_in(page)
    page.goto(page.base + "#/machines")
    page.wait_for_selector("text=Nog geen machines")
    page.click("button:has-text('Nieuwe machine')")
    page.fill("input[name=name]", "windows")
    page.select_option("select[name=system]", "win11")
    assert page.input_value("input[name=memory]") == "8" and page.input_value("input[name=disk]") == "80"
    page.fill("input[name=memory]", "2")
    page.fill("input[name=cpus]", "1")
    page.fill("input[name=disk]", "20")
    iso = tmp_path / "win11.iso"
    iso.write_bytes(b"iso" * 1000)
    page.set_input_files("dialog input[type=file]", str(iso))
    page.wait_for_function("document.querySelector('select[name=iso]').value.endsWith('win11.iso')")
    page.click("dialog button:has-text('Maken')")
    page.wait_for_selector(".rows b:has-text('windows')")
    assert "Windows 11 · 2 GB · 1 kern" in page.inner_text(".rows")
    page.click("[aria-label=Afsluiten]")
    page.wait_for_selector("[aria-label=Starten]")
    page.click("[aria-label=Meer]")
    page.click(".menu :text-is('Verwijderen')")
    page.click("dialog button.danger")
    page.wait_for_selector("text=Nog geen machines")
