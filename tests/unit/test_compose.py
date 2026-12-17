"""Elk precies geval uit de opdracht heeft hier een eigen test."""
import difflib
import pytest
from conftest import FIXTURES
from glassos.compose import edit, model, validate, variables
from glassos.core.errors import Fout

SNATCH = (FIXTURES / "snatch.yml").read_text()


def op(text, **o):
    return edit.apply(text, o)[0]


def diff(a, b):
    return [l for l in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
            if l[0] in "+-" and l[:3] not in ("+++", "---")]


def svc(text, name):
    return next(s for s in model.form(text)["services"] if s["name"] == name)


BASE = """services:
  web:
    image: nginx
    ports:
      - "8080:80"
    environment:
      - A=1
"""


def test_hostpoort_wijzigen_vervangt_alleen_het_getal():
    new = op(BASE, op="set", service="web", section="ports", index=0, part="host", value="9090")
    assert diff(BASE, new) == ['-      - "8080:80"', '+      - "9090:80"']


def test_poort_toevoegen_met_zelfde_inspringing_en_aanhalingstekens():
    new = op(BASE, op="add", service="web", section="ports", row={"host": "81", "container": "81"})
    assert diff(BASE, new) == ['+      - "81:81"']


def test_poortblok_wordt_aangemaakt():
    text = "services:\n  web:\n    image: nginx\n  db:\n    image: x\n"
    new = op(text, op="add", service="web", section="ports", row={"host": "1", "container": "2"})
    assert new == 'services:\n  web:\n    image: nginx\n    ports:\n      - "1:2"\n  db:\n    image: x\n'


def test_rij_verwijderen_laat_commentaar_staan():
    new = op(SNATCH, op="remove", service="sabnzbd", section="volumes", index=1)
    assert diff(SNATCH, new) == ["-      - ${SAB_INCOMPLETE:?Vul de map voor onvolledige downloads in}:/incomplete-downloads"]
    assert "# hier komen onvolledige downloads" in new


def test_laatste_rij_verwijderen_houdt_compose_geldig():
    new = op(BASE, op="remove", service="web", section="ports", index=0)
    assert "ports" not in new and "environment" in new


def test_variabele_op_elke_plek_zonder_restant():
    new, extra = edit.apply(SNATCH, {"op": "fill", "name": "DC_PASS", "value": "geheim"})
    assert "DC_PASS:?" not in new and "${DC_PASS" not in new
    assert len(extra["places"]) == 2
    assert "PASS: geheim" in new and "TRANSMISSION_PASS=geheim" in new


def test_standaardwaarde_typen_en_leegmaken_zet_uitdrukking_terug():
    field = svc(SNATCH, "sabnzbd")["environment"][0]["value"]
    assert field == {"v": "", "var": "PUID", "ph": "Standaard: 1000", "raw": "${PUID:-1000}"}
    new, extra = edit.apply(SNATCH, {"op": "fill", "name": "PUID", "value": "12"})
    assert "${PUID" not in new
    newer = op(new, op="refill", name="PUID", places=extra["places"], old="12", value="1234")
    assert newer.count("1234") == 2
    assert op(newer, op="refill", name="PUID", places=extra["places"], old="1234", value="") == SNATCH


def test_verplichte_variabele_in_poort_en_pad():
    text = op(SNATCH, op="fill", name="PEERPORT", value="50000")
    assert "- 50000:50000/udp" in text and "PEERPORT: 50000" in text
    text = op(SNATCH, op="fill", name="SAB_INCOMPLETE", value="/mnt/Media 2/incomplete")
    assert svc(text, "sabnzbd")["volumes"][1]["host"]["v"] == "/mnt/Media 2/incomplete"


def test_waarde_leegmaken_behoudt_regel():
    for text, index in ((BASE, 0),):
        new = op(text, op="set", service="web", section="environment", index=index, part="value", value="")
        assert "- A=" in new
    mapped = "services:\n  w:\n    image: a\n    environment:\n      B: x\n"
    new = op(mapped, op="set", service="w", section="environment", index=0, part="value", value="")
    assert 'B: ""' in new and svc(new, "w")["environment"][0]["value"]["v"] == ""


def test_appdata_pad():
    new = op(SNATCH, op="set", service="snatch", section="volumes", index=0, part="host", value="${APPDATA}/sab/config")
    assert "- ${APPDATA}/sab/config:/data" in new
    field = svc(new, "snatch")["volumes"][0]["host"]
    assert field["soort"] == "appdata" and field["v"] == "sab/config"
    new = op(SNATCH, op="set", service="snatch", section="volumes", index=0, part="host", value="/srv/x")
    assert svc(new, "snatch")["volumes"][0]["host"]["soort"] == "pad"


def test_lijst_blijft_lijst_en_map_blijft_map():
    new = op(SNATCH, op="set", service="sabnzbd", section="environment", index=2, part="value", value="UTC")
    assert "- TZ=UTC" in new
    new = op(SNATCH, op="set", service="transmission", section="environment", index=2, part="value", value="job")
    assert "USER: job" in new


@pytest.mark.parametrize("value", ["a: b", "x # y", 'q"uote', "it's", "pa$word", "$$", "100%", "[x]", "{y}",
                                   "true", "null", "~", " spatie ", "- streep", "*ster", "&en", "a\\b", "é€", "7000:"])
@pytest.mark.parametrize("service,index", [("sabnzbd", 2), ("transmission", 2)])
def test_vreemde_waarden(value, service, index):
    new = op(SNATCH, op="set", service=service, section="environment", index=index, part="value", value=value)
    field = svc(new, service)["environment"][index]["value"]
    assert (field["v"] if "var" not in field else field["raw"]) == value


def test_dollar_wordt_dubbel():
    new = op(BASE, op="set", service="web", section="environment", index=0, part="value", value="a$b")
    assert "A=a$$b" in new
    assert variables.interpolate("a$$b ${X:-y} ${Z}", {"Z": "1"}) == "a$b y 1"


def test_halve_regel_blijft_staan():
    new = op(BASE, op="set", service="web", section="ports", index=0, part="container", value="")
    assert svc(new, "web")["ports"][0]["host"]["v"] == "8080"
    typed = BASE.replace('"8080:80"', "7000:")
    row = svc(typed, "web")["ports"][0]
    assert row["host"]["v"] == "7000" and row["container"]["v"] == ""
    fixed = op(typed, op="set", service="web", section="ports", index=0, part="container", value="80")
    assert '7000:80' in fixed


def test_ongeldige_yaml_geeft_melding():
    with pytest.raises(Fout, match="geldige YAML"):
        model.form("services:\n  a: [")


def test_service_toevoegen_in_tekst():
    more = BASE + "  extra:\n    image: y\n"
    assert [s["name"] for s in model.form(more)["services"]] == ["web", "extra"]
    assert svc(more, "web") == svc(BASE, "web")


def test_zimaos_omzetting_alle_composes():
    new = edit.to_appdata(SNATCH)
    assert "${APPDATA}/sab/config:/config" in new and "/DATA/Downloads:/downloads" in new
    assert "/DATA/AppData/" not in new
    long = "services:\n  a:\n    image: b\n    volumes:\n      - type: bind\n        source: /DATA/AppData/a/x y\n        target: /c\n"
    assert "source: ${APPDATA}/a/x y" in edit.to_appdata(long)


def test_long_syntax_en_flow():
    text = ("services:\n  a:\n    image: b\n    ports:\n      - target: 80\n        published: \"81\"\n"
            "    environment: {X: 1, Y: 2}\n")
    new = op(text, op="set", service="a", section="ports", index=0, part="host", value="90")
    assert 'published: "90"' in new
    new = op(new, op="remove", service="a", section="environment", index=0)
    assert "{Y: 2}" in new
    new = op(new, op="add", service="a", section="environment", row={"key": "Z", "value": "3"})
    assert [r["key"] for r in svc(new, "a")["environment"]] == ["Y", "Z"]


def test_commentaar_en_x_casaos_blijven():
    new = op(SNATCH, op="set", service="snatch", section="image", value="nginx")
    assert "image: nginx # eigen app" in new and new.split("x-casaos:")[1] == SNATCH.split("x-casaos:")[1]


def test_vertaling_van_composefouten():
    assert validate.translate('required variable DC_PASS is missing a value: Vul DC_PASS in').startswith("Vul DC_PASS")


def test_docker_compose_keurt_snatch_goed_na_invullen():
    import shutil, subprocess
    if not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True).returncode:
        pytest.skip("docker compose niet aanwezig")
    text = edit.to_appdata(SNATCH)
    text = op(text, op="fill", name="DC_PASS", value="p@ss: #'\"$x")
    text = op(text, op="fill", name="SAB_INCOMPLETE", value="/mnt/Media 2/inc")
    validate.validate(text, "snatch", {"APPDATA": "/srv/appdata"})


def test_variabele_met_map_in_appdata():
    new = op(SNATCH, op="fill", name="SAB_INCOMPLETE", value="${APPDATA}/sab/inc$x")
    assert "- ${APPDATA}/sab/inc$$x:/incomplete-downloads" in new
