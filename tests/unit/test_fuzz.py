"""Duizenden willekeurige formulierwijzigingen op de Snatch-compose."""
import random
import yaml
from conftest import FIXTURES
from glassos.compose import edit, model

SNATCH = (FIXTURES / "snatch.yml").read_text()
ALPHABET = ["a", "Z", "0", "7", " ", ":", "#", "'", '"', "$", "{", "}", "[", "]", ",", "-", "&", "*", "!", "|",
            ">", "%", "@", "`", "=", "/", "\\", ".", "é", "?", "~"]


def value(rng):
    text = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 10)))
    while "${" in text:  # variabelen typen wordt apart getest
        text = text.replace("${", "$")
    return text


def shown(field):
    return field["raw"] if "var" in field else field["v"]


def test_fuzz():
    rng = random.Random(7)
    text = SNATCH
    done = 0
    for step in range(6000):
        if step % 150 == 0:
            text = SNATCH
        services = model.form(text)["services"]
        service = rng.choice(services)
        section = rng.choice(["ports", "volumes", "environment", "image", "restart"])
        action = rng.choice(["set", "set", "set", "add", "remove"])
        o = {"op": action, "service": service["name"], "section": section}
        if section in ("image", "restart"):
            o.update(op="set", value=value(rng))
        else:
            rows = service[section]
            part = {"ports": ["host", "container"], "volumes": ["host", "container", "ro"],
                    "environment": ["value"]}[section]
            if action == "add":
                o["row"] = {"host": "1", "container": "/x", "key": f"K{step}", "value": value(rng)}
            elif not rows:
                continue
            else:
                o["index"] = rng.randrange(len(rows))
                if action == "set":
                    o["part"] = rng.choice(part)
                    if o["part"] == "ro":
                        o["value"] = rng.choice(["true", "false"])
                    elif section == "environment":
                        o["value"] = value(rng)
                    else:  # poorten en paden bevatten zelf geen dubbele punt of spatie aan de rand
                        o["value"] = value(rng).replace(":", "").replace("[", "").replace("]", "").strip()
                        if section == "ports":
                            o["value"] = o["value"].replace("/", "")
        before = text
        text, _ = edit.apply(text, o)
        yaml.compose(text)
        after = next(s for s in model.form(text)["services"] if s["name"] == o["service"])
        done += 1
        if o["op"] == "set":
            if section in ("image", "restart"):
                assert shown(after[section]) == o["value"], (o, before)
            elif o["part"] == "ro":
                assert after[section][o["index"]]["ro"] == (o["value"] == "true"), (o, before)
            else:
                field = after[section][o["index"]][o["part"]]
                got = field["raw"] if field.get("soort") == "appdata" else shown(field)
                expected = o["value"]
                if field.get("soort") == "appdata" and expected.startswith("${APPDATA}"):
                    continue
                if field.get("soort") == "appdata":
                    from glassos.compose.variables import encode
                    expected = encode(expected)
                assert got == expected, (o, before, text)
        elif o["op"] == "remove":
            old = next(s for s in model.form(before)["services"] if s["name"] == o["service"])[section]
            assert after[section] == old[:o["index"]] + old[o["index"] + 1:], (o, before, text)
        assert "x-casaos:" in text and "depends_on:" in text and "# hier komen" in text
    assert done > 4000
