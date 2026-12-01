from datetime import datetime

from iot.anomaly import AnomalyJob, find_anomalies
from tests.conftest import simulate


def evaluate(seed: int):
    data, truth = simulate(4000, seed=seed, anomaly_prob=0.002)
    found = find_anomalies(data, datetime.min)
    got = {data.index(r) for r, _ in found}
    visible = {i for i in truth if data[i].status != "fault"}  # faults are excluded by design
    return got, visible


def test_finds_injected_spikes_with_few_false_alarms():
    tp = fp = fn = 0
    for seed in range(4):
        got, truth = evaluate(seed)
        tp, fp, fn = tp + len(got & truth), fp + len(got - truth), fn + len(truth - got)
    assert tp / (tp + fn) >= 0.9, "recall"
    assert tp / (tp + fp) >= 0.9, "precision"


def test_quiet_on_clean_data():
    data, _ = simulate(4000, seed=7, anomaly_prob=0.0)
    assert find_anomalies(data, datetime.min) == []


def test_too_little_data_returns_nothing():
    data, _ = simulate(100, anomaly_prob=0.2)
    assert find_anomalies(data, datetime.min) == []


def test_only_readings_after_since_are_reported():
    data, _ = simulate(4000, seed=0, anomaly_prob=0.002)
    cut = data[2000].ts
    assert all(r.ts > cut for r, _ in find_anomalies(data, cut))


def test_job_stores_anomalies_once(repo):
    data, _ = simulate(3000, seed=0, anomaly_prob=0.002)
    repo.insert_readings(data)
    job = AnomalyJob(repo, train_rows=5000)
    first = job.run_once()
    assert first > 0 and len(repo.anomalies("Press-01", limit=500)) == first
    assert job.run_once() == 0  # nothing new
    assert len(repo.anomalies("Press-01", limit=500)) == first
    assert all(a["score"] < 0 for a in repo.anomalies("Press-01"))
