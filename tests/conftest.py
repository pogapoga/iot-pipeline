from datetime import datetime, timedelta

import pytest

from iot.db import Repository, init_db, make_engine
from iot.models import Reading
from iot.simulator import PROFILES, MachineSim


@pytest.fixture
def repo(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    return Repository(engine)


def simulate(n: int, machine: str = "Press-01", seed: int = 1, anomaly_prob: float = 0.0,
             start: datetime = datetime(2026, 11, 1), step_s: int = 2):
    """Returns (readings, set of indexes that are injected anomalies)."""
    profile = next(p for p in PROFILES if p.name == machine)
    sim = MachineSim(profile, seed=seed, anomaly_prob=anomaly_prob)
    out, truth = [], set()
    for i in range(n):
        power, status = sim.step()
        out.append(Reading(machine=machine, ts=start + timedelta(seconds=i * step_s),
                           power_kw=power, status=status, source="mqtt"))
        if sim.last_was_anomaly:
            truth.add(i)
    return out, truth
