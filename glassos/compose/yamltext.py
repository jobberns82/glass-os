"""YAML-knooppunten met posities: lezen en ter plekke vervangen."""
import json
import yaml
from ..core.errors import Fout

Scalar, Seq, Map = yaml.ScalarNode, yaml.SequenceNode, yaml.MappingNode


def parse(text):
    try:
        return yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        line = f" op regel {mark.line + 1}" if mark else ""
        raise Fout(f"De tekst is geen geldige YAML{line}") from None
    except (yaml.YAMLError, RecursionError):
        raise Fout("De tekst is geen geldige YAML") from None


def get(node, key):
    if isinstance(node, Map):
        for k, v in node.value:
            if k.value == key:
                return v
    return None


def entry(node, key):
    if isinstance(node, Map):
        for k, v in node.value:
            if k.value == key:
                return k, v
    return None


def is_null(node):
    return node is None or (isinstance(node, Scalar) and node.tag.endswith(":null")
                            and not node.style)


def string(node):
    if not isinstance(node, Scalar) or is_null(node):
        return ""
    return node.value


def at(root, path):
    node = root
    for step in path:
        if isinstance(node, Map):
            node = get(node, step)
        elif isinstance(node, Seq) and isinstance(step, int) and 0 <= step < len(node.value):
            node = node.value[step]
        else:
            return None
    return node


def scalars(node, path=(), seen=None):
    """Alle waarden (geen sleutels) met hun pad."""
    seen = set() if seen is None else seen
    if id(node) in seen:
        return
    seen.add(id(node))
    if isinstance(node, Scalar):
        yield list(path), node
    elif isinstance(node, Seq):
        for index, item in enumerate(node.value):
            yield from scalars(item, (*path, index), seen)
    elif isinstance(node, Map):
        for key, value in node.value:
            yield from scalars(value, (*path, key.value), seen)


def _plain_ok(value, flow):
    if not value or value != value.strip() or "\n" in value:
        return False
    if flow and any(c in value for c in ",[]{}"):
        return False
    try:
        node = yaml.compose(f"k: {value}\n", Loader=yaml.SafeLoader)
        item = node.value[0][1]
        items = yaml.compose(f"- {value}\n", Loader=yaml.SafeLoader).value
    except yaml.YAMLError:
        return False
    for found in (item, items[0]):
        if not isinstance(found, Scalar) or found.value != value or found.style or is_null(found):
            return False
    return True


def quote(value, style=None, flow=False):
    """Bron voor een waarde, zo veel mogelijk in de bestaande aanhaalstijl."""
    printable = all(c.isprintable() for c in value)
    if style == "'" and printable:
        return "'" + value.replace("'", "''") + "'"
    if style != '"' and _plain_ok(value, flow):
        return value
    return json.dumps(value, ensure_ascii=False) if printable else json.dumps(value)


def span(text, node):
    """Begin en einde van een waarde, zonder anker en zonder witruimte erachter."""
    start, end = node.start_mark.index, node.end_mark.index
    while start < end and text[start] in "&!":
        while start < end and not text[start].isspace():
            start += 1
        while start < end and text[start].isspace():
            start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def replace_scalar(text, node, value, flow=False):
    if not isinstance(node, Scalar):
        raise Fout("Dit veld kan alleen in de tekst worden aangepast")
    start, end = span(text, node)
    new = quote(value, node.style, flow)
    if start == end:  # lege waarde: "sleutel:" krijgt een spatie
        if text[:start].endswith((":", "-")):
            new = " " + new
    return text[:start] + new + text[end:]


def last_index(node):
    """Laatste teken dat echt bij dit knooppunt hoort (zonder commentaar erna)."""
    if isinstance(node, Scalar) or node.flow_style:
        return node.end_mark.index
    children = node.value if isinstance(node, Seq) else [v for pair in node.value for v in pair]
    return max((last_index(c) for c in children), default=node.end_mark.index)


def line_start(text, index):
    return text.rfind("\n", 0, index) + 1


def line_end(text, index):
    """Positie net na de regel waarop index-1 staat."""
    if index and text[index - 1] == "\n":
        return index
    found = text.find("\n", index)
    return len(text) if found < 0 else found + 1


def newline(text):
    return "\r\n" if "\r\n" in text else "\n"


def insert_lines(text, position, lines):
    nl = newline(text)
    if position and text[position - 1] != "\n":
        text = text[:position] + nl + text[position:]
        position += len(nl)
    return text[:position] + "".join(line + nl for line in lines) + text[position:]
