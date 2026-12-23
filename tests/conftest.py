import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
FIXTURES = Path(__file__).parent / "fixtures"


import pytest


@pytest.fixture
def root(tmp_path, monkeypatch):
    """Een nagebootste server in een tijdelijke map."""
    from glassos.apps import registry
    from glassos.core import devmode, jobs, paths, run
    from glassos.disks import smart
    from glassos.system import packages, users
    real_listing, real_runner = users.listing, run._runner
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(paths, "DEV", True)

    def offline(*_args, **_kwargs):
        raise registry.Onbereikbaar("geen netwerk in de tests")
    monkeypatch.setattr(registry, "fetch", offline)
    fake = devmode.activate()
    jobs._jobs.clear()
    smart._cache.clear()
    packages._known.clear()
    yield type("Server", (), {"path": tmp_path, "fake": fake})
    for job in list(jobs._jobs.values()):                           # een taak die nog loopt hoort bij deze nagebootste server
        job.thread.join(10)
    users.listing = real_listing
    run.use(real_runner)


def finish(job):
    job.thread.join(30)
    assert job.state != "bezig"
    return job
