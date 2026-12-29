"""Achtergrondtaken. Per sleutel (bijvoorbeeld een app) één tegelijk."""
import threading
from . import log
from .errors import Fout

_jobs = {}
_lock = threading.Lock()


class Job:
    def __init__(self, key, title):
        self.key, self.title = key, title
        self.state = "bezig"
        self.error = ""
        self.lines = []
        self.notes = []

    def line(self, text):
        self.lines.append(text)
        del self.lines[:-400]

    def view(self):
        return {"key": self.key, "titel": self.title, "status": self.state,
                "fout": self.error, "meldingen": self.notes}


def start(key, title, work, quiet=False):
    """Start een taak. Met quiet komt alleen een mislukking in het logboek."""
    with _lock:
        current = _jobs.get(key)
        if current and current.state == "bezig":
            raise Fout(f"Er loopt al een taak: {current.title}", 409)
        job = _jobs[key] = Job(key, title)

    def runner():
        try:
            work(job)
            job.state = "klaar"
            if not quiet:
                log.add("taak", title)
        except Fout as fout:
            job.state, job.error = "mislukt", str(fout)
            log.error("taak", f"{title} mislukt: {fout}")
        except Exception as fout:  # taak mag de dienst nooit omver trekken
            job.state, job.error = "mislukt", f"Onverwachte fout: {fout}"
            log.error("taak", f"{title} mislukt: {fout!r}")

    job.thread = threading.Thread(target=runner, daemon=True)
    job.thread.start()
    return job


def running(ignore=()):
    """Titel van een taak die nu loopt, of leeg."""
    return next((job.title for key, job in list(_jobs.items()) if job.state == "bezig" and key not in ignore), "")


def get(key):
    return _jobs.get(key)


def busy(key):
    job = _jobs.get(key)
    return bool(job and job.state == "bezig")


def views():
    return {key: job.view() for key, job in list(_jobs.items())}


def clear(key):
    with _lock:
        if not busy(key):
            _jobs.pop(key, None)
