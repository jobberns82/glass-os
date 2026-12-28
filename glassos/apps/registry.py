"""Nieuwste versie van een image opvragen bij de registry, zonder iets op te halen.

Zo werken ook Docker zelf en de gangbare updatecontroles: alleen de digest van het manifest onder de tag wordt
vergeleken met de digest van het image dat draait. Een controle kost daardoor één klein verzoek per image."""
import http.client
import json
import platform
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

TIMEOUT = 15
ACCEPT = ", ".join(["application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"])
ARCH = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64", "armv7l": "arm"}.get(platform.machine(), platform.machine())


REASONS = {401: "geen toegang, mogelijk een privé-image", 403: "geen toegang, mogelijk een privé-image",
           404: "deze image of versie bestaat niet meer", 429: "de registry vraagt om later terug te komen"}


class Onbereikbaar(Exception):
    """De registry geeft geen antwoord of laat ons er niet in (bijvoorbeeld een privé-image)."""


def parse(image):
    """(registry, repository, tag) van een image-verwijzing; None als die vastgezet is op een digest."""
    if not image or image.startswith("sha256:") or "@" in image:
        return None
    rest, tag = image, "latest"
    if rest.rfind(":") > rest.rfind("/"):
        rest, tag = rest[:rest.rfind(":")], rest[rest.rfind(":") + 1:]
    parts = rest.split("/")
    host = "docker.io"
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host = parts.pop(0)
    repo = "/".join(parts)
    if host == "docker.io" and "/" not in repo:
        repo = "library/" + repo
    return host, repo, tag


def fetch(url, method="GET", token=""):
    """(status, headers, body). Aparte functie zodat tests geen netwerk nodig hebben."""
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "glassOS", "Accept": ACCEPT})
    if token:  # niet meesturen bij een doorverwijzing: de opslag erachter weigert een vreemde sleutel
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 (https of lokaal, zie _url)
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, b""
    except (OSError, http.client.HTTPException):
        raise Onbereikbaar(f"geen verbinding met {urlparse(url).hostname}") from None


def _url(host, repo, kind, what):
    local = host.split(":")[0] in ("localhost", "127.0.0.1")
    return f"{'http' if local else 'https'}://{'registry-1.docker.io' if host == 'docker.io' else host}/v2/{repo}/{kind}/{what}"


def _token(challenge, repo):
    """Anonieme toegangssleutel voor publieke images, zoals Docker die zelf ook vraagt."""
    match = re.match(r"\s*Bearer\s+(.*)", challenge, re.I)
    if not match:
        raise Onbereikbaar("de registry vraagt om inloggen")
    fields = dict(re.findall(r'(\w+)="([^"]*)"', match.group(1)))
    realm = urlparse(fields.get("realm", ""))
    if realm.scheme != "https" or not realm.netloc:
        raise Onbereikbaar("ongeldig inlogadres van de registry")
    query = f"service={fields.get('service', '')}&scope={fields.get('scope') or f'repository:{repo}:pull'}"
    status, _, body = fetch(f"{fields['realm']}?{query}")
    if status != 200:
        raise Onbereikbaar("geen toegang tot de registry, mogelijk een privé-image")
    try:
        data = json.loads(body)
        return data.get("token") or data["access_token"]
    except (ValueError, KeyError, AttributeError):
        raise Onbereikbaar("de registry gaf geen toegangssleutel") from None


def _get(host, repo, kind, what, method="GET"):
    url, token = _url(host, repo, kind, what), ""
    for _ in range(2):
        status, answer, body = fetch(url, method, token)
        if status == 401 and not token:
            token = _token(answer.get("www-authenticate", ""), repo)
            continue
        if status == 200:
            return answer, body
        raise Onbereikbaar(REASONS.get(status, f"de registry antwoordde met status {status}"))
    raise Onbereikbaar("geen toegang tot de registry")


def digest(host, repo, tag):
    """Digest van het manifest onder de tag; dat is wat 'docker pull' ook vergelijkt."""
    answer, _ = _get(host, repo, "manifests", tag, "HEAD")
    if not answer.get("docker-content-digest"):
        raise Onbereikbaar("de registry geeft geen digest")
    return answer["docker-content-digest"]


def version(host, repo, tag_digest):
    """Versielabel van de nieuwste image (voor de melding 'nieuwe versie'). Leeg als de maker geen label zet."""
    try:
        manifest = json.loads(_get(host, repo, "manifests", tag_digest)[1])
        if "manifests" in manifest:
            pick = next((m for m in manifest["manifests"] if m.get("platform", {}).get("os") == "linux"
                         and m["platform"].get("architecture") == ARCH), None)
            if not pick:
                return ""
            manifest = json.loads(_get(host, repo, "manifests", pick["digest"])[1])
        config = json.loads(_get(host, repo, "blobs", manifest["config"]["digest"])[1])
        return (config.get("config", {}).get("Labels") or {}).get("org.opencontainers.image.version", "")
    except (Onbereikbaar, ValueError, KeyError, TypeError):
        return ""
