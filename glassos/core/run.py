"""Eén plek om programma's uit te voeren. Nooit via een shell."""
import os
import subprocess
from dataclasses import dataclass
from . import dockerapi
from .errors import Fout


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

    def stream(self, args, on_line, env=None, cwd=None):
        try:
            process = subprocess.Popen(
                [str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", cwd=cwd,
                env={**os.environ, "LC_ALL": "C.UTF-8", **(env or {})})
        except FileNotFoundError:
            on_line(f"{args[0]} is niet geïnstalleerd")
            return 127
        for line in process.stdout:
            on_line(line.rstrip("\n"))
        return process.wait()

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
