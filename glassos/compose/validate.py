"""Controle door Docker Compose zelf."""
import os
import re
import tempfile
from ..core import run
from ..core.errors import Fout

TRANSLATIONS = [
    (r'required variable (\S+) is missing a value:? ?(.*)', r"Vul \1 in. \2"),
    (r"service \"(.+?)\" has neither an image nor a build context.*", r"Service \1 heeft geen image"),
    (r"service \"(.+?)\" refers to undefined volume (.+?):.*", r"Service \1 gebruikt een volume dat niet bestaat: \2"),
    (r"service \"(.+?)\" refers to undefined network (.+?):.*", r"Service \1 gebruikt een netwerk dat niet bestaat: \2"),
    (r"services\.(\S+) Additional property (\S+) is not allowed", r"Onbekende instelling \2 bij service \1"),
    (r"invalid (?:container )?port:? ?(.*)", r"Ongeldige poort \1"),
    (r"no port specified: ?(.*)", r"Poort ontbreekt: \1"),
]


def translate(message):
    lines = [l for l in message.strip().splitlines() if l and "level=warning" not in l]
    line = lines[-1] if lines else "onbekende fout"
    line = re.sub(r"^(validating \S+: |error while interpolating [^:]+: )", "", line)
    for pattern, replacement in TRANSLATIONS:
        match = re.search(pattern, line)
        if match:
            return match.expand(replacement).strip()
    return f"Docker Compose keurt de tekst af: {line}"


def validate(text, project, env, directory=None):
    with tempfile.TemporaryDirectory() as temp:
        path = os.path.join(temp, "docker-compose.yml")
        with open(path, "w") as handle:
            handle.write(text)
        result = run.run(["docker", "compose", "-p", project, "--project-directory", directory or temp,
                          "-f", path, "config", "-q"], env=env, timeout=60)
    if not result.ok:
        raise Fout(translate(result.err or result.out))
