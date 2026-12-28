"""Gegevens rechtstreeks bij Docker opvragen via de lokale socket. Alleen lezen (GET).

Nauwkeuriger en lichter dan 'docker stats': exacte tellers in plaats van afgeronde tekst, zonder los programma per meting."""
import http.client
import json
import socket
from .errors import Fout

SOCKET = "/var/run/docker.sock"


class _Connection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def get(path, timeout=15):
    connection = _Connection("docker", timeout=timeout)
    try:
        connection.request("GET", path)
        answer = connection.getresponse()
        body = answer.read()
        if answer.status != 200:
            raise Fout(f"Docker gaf een fout ({answer.status})", 404 if answer.status == 404 else 400)
        return json.loads(body)
    except (OSError, http.client.HTTPException, ValueError):
        raise Fout("Docker antwoordt niet") from None
    finally:
        connection.close()
