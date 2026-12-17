"""${VAR}, ${VAR:-standaard}, ${VAR:?melding} en $$."""
import re
from dataclasses import dataclass

NAME = r"[A-Za-z_][A-Za-z0-9_]*"
RESERVED = {"APPDATA", "AppID"}


@dataclass
class Ref:
    start: int
    end: int
    name: str
    op: str = ""
    arg: str = ""


def refs(text):
    """Alle variabelen op het hoogste niveau. $$ telt niet mee."""
    found, i = [], 0
    while i < len(text):
        if text[i] != "$":
            i += 1
        elif text.startswith("$$", i):
            i += 2
        elif text.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(text) and depth:
                if text.startswith("${", j):
                    depth, j = depth + 1, j + 2
                    continue
                if text[j] == "}":
                    depth -= 1
                j += 1
            match = re.fullmatch(rf"({NAME})(:?[-?+])?(.*)", text[i + 2:j - 1], re.S)
            if depth or not match or (match[3] and not match[2]):
                i += 2
                continue
            found.append(Ref(i, j, match[1], match[2] or "", match[3]))
            i = j
        else:
            match = re.match(NAME, text[i + 1:])
            if match:
                found.append(Ref(i, i + 1 + match.end(), match[0]))
                i += 1 + match.end()
            else:
                i += 1
    return found


def whole(text):
    """De variabele als het veld alleen uit die variabele bestaat."""
    found = refs(text)
    if len(found) == 1 and found[0].start == 0 and found[0].end == len(text) \
            and found[0].name not in RESERVED:
        return found[0]
    return None


def placeholder(ref):
    if ref.op.endswith("-"):
        return f"Standaard: {ref.arg}"
    if ref.op.endswith("?"):
        return ref.arg or f"Vul {ref.name} in"
    return f"{ref.name} (mag leeg blijven)"


def all_names(text):
    names = []
    for ref in refs(text):
        names.append(ref)
        if ref.arg:
            names += all_names(ref.arg)
    return names


def interpolate(text, env):
    out, pos = [], 0
    for ref in refs(text):
        out.append(text[pos:ref.start].replace("$$", "$"))
        value = env.get(ref.name)
        present = value is not None and (value != "" or not ref.op.startswith(":"))
        if ref.op.endswith("-"):
            out.append(value if present else interpolate(ref.arg, env))
        elif ref.op.endswith("+"):
            out.append(interpolate(ref.arg, env) if present else "")
        else:
            out.append(value or "")
        pos = ref.end
    out.append(text[pos:].replace("$$", "$"))
    return "".join(out)


def escape(value):
    """Letterlijke waarde: elk dollarteken wordt $$."""
    return value.replace("$", "$$")


def encode(value):
    """Invoer uit een gewoon veld: geldige ${...} blijft, los dollarteken wordt $$."""
    keep = {r.start: r.end for r in refs(value.replace("$$", "\0\0")) if value[r.start:r.start + 2] == "${"}
    out, i = [], 0
    while i < len(value):
        if i in keep:
            out.append(value[i:keep[i]])
            i = keep[i]
        elif value.startswith("$${", i):
            out.append("$${")
            i += 3
        elif value[i] == "$":
            out.append("$$")
            i += 1
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def display(text):
    return re.sub(r"\$\$(?!\{)", "$", text)


def substitute(text, name, value):
    """Vervang elke uitdrukking met deze naam door een letterlijke waarde."""
    prefix = "${APPDATA}/"  # een map binnen appdata blijft dat ook via een variabele
    for ref in reversed(refs(text)):
        if ref.name == name:
            literal = prefix + escape(value[len(prefix):]) if value.startswith(prefix) else escape(value)
            text = text[:ref.start] + literal + text[ref.end:]
        elif ref.arg:
            inner = substitute(ref.arg, name, value)
            if inner != ref.arg:
                text = text[:ref.start] + "${" + ref.name + ref.op + inner + "}" + text[ref.end:]
    return text
