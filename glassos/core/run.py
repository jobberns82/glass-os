"""Eén plek om programma's uit te voeren. Nooit via een shell."""
import os
import signal
import subprocess
import threading
from dataclasses import dataclass
from . import dockerapi
from .errors import Fout


LONGEST = 4 * 3600  # seconden; ook een groot image over een trage verbinding past hierin


@dataclass
class Result:
    code: int
    out: str = ""
    err: str = ""

    @property
    def ok(self):
        return self.code == 0


class Runner:
    def run(self, args, input=None, env=None, timeout=120, cwd=None):
        try:
            done = subprocess.run(
                [str(a) for a in args], input=input, capture_output=True, text=True,
                errors="replace", timeout=timeout, cwd=cwd, check=False,
                env={**os.environ, "LC_ALL": "C.UTF-8", **(env or {})})
        except FileNotFoundError:
            return Result(127, "", f"{args[0]} is niet geïnstalleerd")
        except subprocess.TimeoutExpired:
            return Result(124, "", f"{args[0]} reageerde niet op tijd")
        return Result(done.returncode, done.stdout, done.stderr)

    def stream(self, args, on_line, env=None, cwd=None, timeout=LONGEST):
        try:
            process = subprocess.Popen(
                [str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", cwd=cwd, start_new_session=True,
                env={**os.environ, "LC_ALL": "C.UTF-8", **(env or {})})
        except FileNotFoundError:
            on_line(f"{args[0]} is niet geïnstalleerd")
            return 127
        # Een programma dat blijft hangen mag niet voor altijd alle volgende taken tegenhouden.
        stopped = []

        def stop():
            stopped.append(True)
            os.killpg(process.pid, signal.SIGKILL)  # ook wat het programma zelf gestart heeft, zoals 'docker compose' doet
        timer = threading.Timer(timeout, stop)
        timer.daemon = True
        timer.start()
        try:
            for line in process.stdout:
                on_line(line.rstrip("\n"))
            code = process.wait()
        finally:
            timer.cancel()
        if stopped:
            on_line(f"{args[0]} duurde te lang en is gestopt")
        return code

    def api(self, path):
        return dockerapi.get(path)


_runner = Runner()


def use(runner):
    global _runner
    _runner = runner


def run(args, **kwargs):
    return _runner.run(args, **kwargs)


def stream(args, on_line, **kwargs):
    return _runner.stream(args, on_line, **kwargs)


def api(path):
    """Antwoord van Docker zelf (alleen lezen). Gooit Fout als Docker niet antwoordt."""
    return _runner.api(path)


def must(args, message, **kwargs):
    result = run(args, **kwargs)
    if not result.ok:
        detail = (result.err or result.out).strip().splitlines()
        raise Fout(f"{message}: {detail[-1] if detail else 'onbekende fout'}")
    return result.out
