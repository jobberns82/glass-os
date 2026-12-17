"""Eén wijziging uit het formulier in de tekst zetten. Al het andere blijft staan."""
from . import model
from . import variables as var
from . import yamltext as y
from ..core.errors import Fout

SECTIONS = {"ports", "volumes", "environment"}


def _service(text, name):
    root = y.parse(text)
    services = y.get(root, "services") if root else None
    found = y.entry(services, name)
    if not found:
        raise Fout("Deze service staat niet meer in de tekst")
    return root, found


def _set_key(text, node, key, value, create_in=True):
    """Zet node[key] = value in een mapping; voegt de regel toe als die ontbreekt."""
    current = y.get(node, key)
    if current is not None:
        return y.replace_scalar(text, current, value, bool(node.flow_style))
    if node.flow_style:
        position = node.end_mark.index - 1
        lead = ", " if node.value else ""
        return text[:position] + f"{lead}{key}: {y.quote(value, flow=True)}" + text[position:]
    indent = " " * node.value[0][0].start_mark.column
    position = y.line_end(text, y.last_index(node))
    return y.insert_lines(text, position, [f"{indent}{y.quote(key)}: {y.quote(value)}"])


def set_field(text, service, section, value, index=None, part=None):
    root, (key_node, node) = _service(text, service)
    value = str(value)
    if section in ("image", "restart"):
        if not isinstance(node, y.Map):
            raise Fout("Deze service is leeg; vul eerst iets in de tekst in")
        if value == "" and y.get(node, section) is None:
            return text
        return _set_key(text, node, section, var.encode(value))
    if section not in SECTIONS:
        raise Fout("Onbekend veld")
    block = y.get(node, section)
    flow = bool(getattr(block, "flow_style", False))
    if section == "environment" and isinstance(block, y.Map):
        rows = [(k, v) for k, v in block.value if k.value != "<<"]
        key, current = rows[index]
        if part == "key":
            return y.replace_scalar(text, key, value, flow)
        return y.replace_scalar(text, current, var.encode(value), flow)
    if not isinstance(block, y.Seq) or not 0 <= index < len(block.value):
        raise Fout("Deze regel staat niet meer in de tekst")
    item = block.value[index]
    if section == "environment":
        row = model.env_rows(block)[index]
        if row["kind"] == "half":
            row["kind"] = "list"
        row["key" if part == "key" else "value"] = value if part == "key" else var.encode(value)
        line = row["key"] if row["kind"] == "bare" and not row["value"] else f"{row['key']}={row['value']}"
        return _replace_item(text, item, line, flow)
    row = model.port_row(item) if section == "ports" else model.volume_row(item)
    if part == "ro":
        on = value in ("true", "True", "1")
        if row["kind"] == "long":
            return _set_key(text, item, "read_only", "true" if on else "false")
        modes = [m for m in row["mode"].split(",") if m not in ("", "ro", "rw")]
        row["mode"] = ",".join((["ro"] if on else []) + modes)
    else:
        if part not in ("host", "container", "protocol"):
            raise Fout("Onbekend veld")
        new = value if part == "protocol" else var.encode(value)
        if part == "protocol" and new == "tcp" and row["protocol"] != "tcp":
            new = ""
        if row["kind"] == "long":
            names = {"ports": {"host": "published", "container": "target", "protocol": "protocol"},
                     "volumes": {"host": "source", "container": "target"}}[section]
            return _set_key(text, item, names[part], new)
        row[part] = new
    line = model.join_port(row) if section == "ports" else model.join_volume(row)
    return _replace_item(text, item, line, flow)


def _replace_item(text, item, value, flow):
    if isinstance(item, y.Scalar):
        return y.replace_scalar(text, item, value, flow)
    # half getypte regel die YAML als mapping ziet
    start = item.start_mark.index
    end = y.last_index(item)
    value_node = item.value[-1][1]
    if y.is_null(value_node):
        end = max(end, text.find(":", item.value[-1][0].end_mark.index) + 1)
    return text[:start] + y.quote(value, flow=flow) + text[end:]


def _new_line(section, row, block):
    if section == "ports":
        data = {"ip": "", "host": var.encode(row.get("host", "")), "container": var.encode(row.get("container", "")),
                "protocol": "udp" if row.get("protocol") == "udp" else ""}
        return model.join_port(data)
    if section == "volumes":
        data = {"host": var.encode(row.get("host", "")), "container": var.encode(row.get("container", "")),
                "mode": "ro" if row.get("ro") else ""}
        return model.join_volume(data)
    return f"{row.get('key', '')}={var.encode(row.get('value', ''))}"


def _indent_step(text, root):
    """Staan lijsten in dit bestand ingesprongen onder hun sleutel of er recht onder?"""
    services = y.get(root, "services")
    for _, service in services.value:
        if isinstance(service, y.Map):
            for key, value in service.value:
                if isinstance(value, y.Seq) and not value.flow_style and value.value:
                    dash = value.start_mark.column
                    return max(0, dash - key.start_mark.column)
    return 2


def add_row(text, service, section, row):
    if section not in SECTIONS:
        raise Fout("Onbekend veld")
    root, (key_node, node) = _service(text, service)
    if not isinstance(node, y.Map):
        raise Fout("Deze service is leeg; vul eerst een image in")
    found = y.entry(node, section)
    block = found[1] if found else None
    if isinstance(block, y.Map):
        key = row.get("key") or "NAAM"
        names = {k.value for k, _ in block.value}
        base, number = key, 2
        while key in names:
            key, number = f"{base}_{number}", number + 1
        value = var.encode(row.get("value", ""))
        if block.flow_style:
            return _set_key(text, block, key, value)
        indent = " " * block.value[0][0].start_mark.column
        position = y.line_end(text, y.last_index(block))
        return y.insert_lines(text, position, [f"{indent}{y.quote(key)}: {y.quote(value)}"])
    if section == "environment" and not row.get("key"):
        row = {**row, "key": "NAAM"}
    value = _new_line(section, row, block)
    if isinstance(block, y.Seq):
        if block.flow_style:
            position = block.end_mark.index - 1
            lead = ", " if block.value else ""
            return text[:position] + lead + y.quote(value, flow=True) + text[position:]
        last = block.value[-1]
        dash = text.rfind("-", 0, last.start_mark.index)
        indent = " " * (dash - y.line_start(text, dash))
        style = last.style if isinstance(last, y.Scalar) else None
        if section != "environment" and isinstance(last, y.Map):
            style = '"'
        position = y.line_end(text, y.last_index(last))
        return y.insert_lines(text, position, [f"{indent}- {y.quote(value, style)}"])
    style = '"' if section == "ports" else None
    step = _indent_step(text, root)
    if found:  # "ports:" zonder regels
        key = found[0]
        indent = " " * (key.start_mark.column + step)
        position = y.line_end(text, key.end_mark.index)
        if not y.is_null(block):
            raise Fout("Dit blok kan alleen in de tekst worden aangepast")
        return y.insert_lines(text, position, [f"{indent}- {y.quote(value, style)}"])
    if node.flow_style:
        raise Fout("Deze service staat op één regel; voeg dit toe in de tekst")
    column = node.value[0][0].start_mark.column
    position = y.line_end(text, y.last_index(node))
    return y.insert_lines(text, position, [f"{' ' * column}{section}:",
                                           f"{' ' * (column + step)}- {y.quote(value, style)}"])


def remove_row(text, service, section, index):
    if section not in SECTIONS:
        raise Fout("Onbekend veld")
    _, (_, node) = _service(text, service)
    found = y.entry(node, section)
    if not found:
        raise Fout("Deze regel staat niet meer in de tekst")
    key, block = found
    is_map = isinstance(block, y.Map)
    items = [p for p in block.value if p[0].value != "<<"] if is_map else block.value
    if not 0 <= index < len(items):
        raise Fout("Deze regel staat niet meer in de tekst")
    item = items[index]
    if block.flow_style:
        first, last = (item[0], item[1]) if is_map else (item, item)
        start, end = first.start_mark.index, last.end_mark.index
        rest = text[end:]
        if rest.lstrip().startswith(","):
            end += len(rest) - len(rest.lstrip()) + 1
            while end < len(text) and text[end] == " ":
                end += 1
        else:
            before = text[:start].rstrip()
            if before.endswith(","):
                start = len(before) - 1
        return text[:start] + text[end:]
    if is_map:
        start = y.line_start(text, item[0].start_mark.index)
        end = y.line_end(text, max(item[0].end_mark.index, y.last_index(item[1])))
    else:
        dash = text.rfind("-", 0, item.start_mark.index)
        start = y.line_start(text, dash)
        end = y.line_end(text, y.last_index(item))
    text = text[:start] + text[end:]
    if len(block.value) == 1:  # leeg blok zou ongeldig zijn
        key_start = y.line_start(text, key.start_mark.index)
        key_end = y.line_end(text, key.end_mark.index)
        text = text[:key_start] + text[key_end:]
    return text


def fill_variable(text, name, value):
    """Vul een variabele op elke plek in. Geeft de tekst en de plekken terug."""
    root = y.parse(text)
    targets = []
    for path, node in y.scalars(root):
        if any(r.name == name for r in var.all_names(node.value)):
            start, end = y.span(text, node)
            targets.append({"path": path, "decoded": node.value, "source": text[start:end]})
    for target in targets:
        node = y.at(y.parse(text), target["path"])
        text = y.replace_scalar(text, node, var.substitute(node.value, name, value))
    return text, targets


def update_places(text, name, places, old, value):
    """Werk eerder ingevulde plekken bij; leeg zet de oorspronkelijke uitdrukking terug."""
    for place in places:
        node = y.at(y.parse(text), place["path"])
        if not isinstance(node, y.Scalar) or node.value != var.substitute(place["decoded"], name, old):
            continue
        if value == "":
            start, end = y.span(text, node)
            text = text[:start] + place["source"] + text[end:]
        else:
            text = y.replace_scalar(text, node, var.substitute(place["decoded"], name, value))
    return text


def to_appdata(text):
    """/DATA/AppData/... wordt ${APPDATA}/... in alle volumes."""
    prefix = "/DATA/AppData/"
    root = y.parse(text)
    services = y.get(root, "services") if root else None
    if not isinstance(services, y.Map):
        return text
    paths = []
    for name, node in services.value:
        volumes = y.get(node, "volumes")
        for index, item in enumerate(volumes.value if isinstance(volumes, y.Seq) else []):
            path = ["services", name.value, "volumes", index]
            paths.append(path + ["source"] if isinstance(item, y.Map) else path)
    for path in paths:
        node = y.at(y.parse(text), path)
        if isinstance(node, y.Scalar) and node.value.startswith(prefix):
            text = y.replace_scalar(text, node, model.APPDATA + "/" + node.value[len(prefix):])
    return text


def apply(text, op):
    """Voer een bewerking uit en controleer dat het resultaat weer te lezen is."""
    kind = op.get("op")
    extra = {}
    try:
        if kind == "set":
            result = set_field(text, op["service"], op["section"], op["value"], op.get("index"), op.get("part"))
        elif kind == "add":
            result = add_row(text, op["service"], op["section"], op.get("row") or {})
        elif kind == "remove":
            result = remove_row(text, op["service"], op["section"], op["index"])
        elif kind == "fill":
            result, extra["places"] = fill_variable(text, op["name"], str(op["value"]))
        elif kind == "refill":
            result = update_places(text, op["name"], op["places"], str(op["old"]), str(op["value"]))
        else:
            raise Fout("Onbekende bewerking")
    except (IndexError, KeyError, TypeError, AttributeError):
        raise Fout("Deze wijziging past niet meer bij de tekst")
    model.form(result)
    return result, extra
