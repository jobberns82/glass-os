"""Van compose-tekst naar formuliergegevens."""
from . import variables as var
from . import yamltext as y

APPDATA = "${APPDATA}"


def split_colon(value):
    """Splits op ':' buiten ${...} en [ipv6]."""
    parts, depth, square, last, i = [], 0, 0, 0, 0
    while i < len(value):
        if value.startswith("${", i):
            depth += 1
            i += 2
            continue
        char = value[i]
        if char == "}" and depth:
            depth -= 1
        elif char == "[" and not depth:
            square += 1
        elif char == "]" and not depth:
            square -= 1
        elif char == ":" and not depth and not square:
            parts.append(value[last:i])
            last = i + 1
        i += 1
    parts.append(value[last:])
    return parts


def split_port(value):
    protocol = ""
    for name in ("tcp", "udp", "sctp"):
        if value.endswith("/" + name):
            value, protocol = value[:-len(name) - 1], name
    parts = split_colon(value)
    if len(parts) == 1:
        return {"ip": "", "host": "", "container": parts[0], "protocol": protocol}
    return {"ip": ":".join(parts[:-2]), "host": parts[-2], "container": parts[-1], "protocol": protocol}


def join_port(p):
    value = p["container"]
    if p["host"] or p["ip"]:
        value = f"{p['host']}:{value}"
    if p["ip"]:
        value = f"{p['ip']}:{value}"
    return value + (f"/{p['protocol']}" if p["protocol"] else "")


def split_volume(value):
    parts = split_colon(value)
    if len(parts) == 1:
        return {"host": "", "container": parts[0], "mode": ""}
    return {"host": parts[0], "container": parts[1], "mode": ":".join(parts[2:])}


def join_volume(v):
    value = v["container"]
    if v["host"] or v["mode"]:
        value = f"{v['host']}:{value}"
    return value + (f":{v['mode']}" if v["mode"] else "")


def port_row(node):
    if isinstance(node, y.Map):
        if y.get(node, "target") is None and y.get(node, "published") is None:
            if len(node.value) == 1 and y.is_null(node.value[0][1]):  # "- 7000:" tijdens typen
                return {"ip": "", "host": node.value[0][0].value, "container": "", "protocol": "", "kind": "half"}
        return {"ip": y.string(y.get(node, "host_ip")), "host": y.string(y.get(node, "published")),
                "container": y.string(y.get(node, "target")),
                "protocol": y.string(y.get(node, "protocol")), "kind": "long"}
    return {**split_port(y.string(node)), "kind": "short"}


def volume_row(node):
    if isinstance(node, y.Map):
        if y.get(node, "target") is None and len(node.value) == 1 and y.is_null(node.value[0][1]):
            return {"host": node.value[0][0].value, "container": "", "ro": False, "kind": "half", "mode": ""}
        read_only = y.string(y.get(node, "read_only")).lower() == "true"
        return {"host": y.string(y.get(node, "source")), "container": y.string(y.get(node, "target")),
                "ro": read_only, "kind": "long", "mode": ""}
    row = split_volume(y.string(node))
    return {**row, "ro": "ro" in row["mode"].split(","), "kind": "short"}


def env_rows(node):
    if isinstance(node, y.Map):
        return [{"key": k.value, "value": y.string(v), "kind": "map"}
                for k, v in node.value if k.value != "<<"]
    if isinstance(node, y.Seq):
        rows = []
        for item in node.value:
            if isinstance(item, y.Map) and item.value:
                rows.append({"key": item.value[0][0].value, "value": y.string(item.value[0][1]), "kind": "half"})
                continue
            key, sep, value = y.string(item).partition("=")
            rows.append({"key": key, "value": value, "kind": "list" if sep else "bare"})
        return rows
    return []


def shown(value):
    """Zoals het formulier een waarde toont."""
    ref = var.whole(value)
    if ref:
        return {"v": "", "var": ref.name, "ph": var.placeholder(ref), "raw": value}
    return {"v": var.display(value), "raw": value}


def volume_host(value, named):
    if value == APPDATA or value.startswith(APPDATA + "/"):
        return {"v": var.display(value[len(APPDATA) + 1:]), "raw": value, "soort": "appdata"}
    field = shown(value)
    field["soort"] = "naam" if value in named else "pad" if value else "appdata"
    return field


def form(text):
    """Geeft de services terug. Gooit Fout bij ongeldige YAML."""
    root = y.parse(text)
    services_node = y.get(root, "services") if root else None
    volumes_node = y.get(root, "volumes") if root else None
    named = {k.value for k, _ in volumes_node.value} if isinstance(volumes_node, y.Map) else set()
    services = []
    if isinstance(services_node, y.Map):
        for key, node in services_node.value:
            ports = y.get(node, "ports")
            volumes = y.get(node, "volumes")
            ports = ports.value if isinstance(ports, y.Seq) else []
            volumes = volumes.value if isinstance(volumes, y.Seq) else []
            services.append({
                "name": key.value,
                "image": shown(y.string(y.get(node, "image"))),
                "restart": shown(y.string(y.get(node, "restart"))),
                "ports": [{"host": shown(r["host"]), "container": shown(r["container"]),
                           "protocol": r["protocol"] or "tcp"} for r in map(port_row, ports)],
                "volumes": [{"host": volume_host(r["host"], named), "container": shown(r["container"]),
                             "ro": r["ro"]} for r in map(volume_row, volumes)],
                "environment": [{"key": r["key"], "value": shown(r["value"])}
                                for r in env_rows(y.get(node, "environment"))],
            })
    top_name = y.string(y.get(root, "name")) if root else ""
    return {"services": services, "name": top_name, "missing": missing(root)}


def missing(root):
    """Verplichte variabelen die nog niet zijn ingevuld."""
    found = {}
    if root:
        for _, node in y.scalars(root):
            for ref in var.all_names(node.value):
                if ref.op.endswith("?") and ref.name not in var.RESERVED:
                    found[ref.name] = ref.arg or f"Vul {ref.name} in"
    return [{"name": name, "melding": text} for name, text in found.items()]
