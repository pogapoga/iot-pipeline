from datetime import datetime, timedelta

from iot.models import Reading
from iot.writer import ReadingWriter
from tests.conftest import simulate


def reading(machine, minutes, power=10.0, status="running"):
    return Reading(machine=machine, ts=datetime(2026, 11, 1) + timedelta(minutes=minutes),
                   power_kw=power, status=status, source="mqtt")


def test_insert_and_latest(repo):
    repo.insert_readings([reading("A", 0), reading("A", 5, 20), reading("B", 3, 5, "idle")])
    latest = {r["machine"]: r for r in repo.latest_per_machine()}
    assert latest["A"]["power_kw"] == 20 and latest["B"]["status"] == "idle"
    assert repo.machine_names() == ["A", "B"]


def test_readings_filter_and_limit(repo):
    repo.insert_readings([reading("A", m) for m in range(10)])
    rows = repo.readings("A", start=datetime(2026, 11, 1, 0, 5), limit=3)
    assert len(rows) == 3 and rows[0]["ts"] > rows[1]["ts"]  # newest first


def test_stats(repo):
    repo.insert_readings([reading("A", 0, 10), reading("A", 30, 30), reading("A", 60, 20, "idle")])
    s = repo.stats("A", datetime(2026, 11, 1))
    assert s["samples"] == 3 and s["avg_power_kw"] == 20 and s["max_power_kw"] == 30
    assert s["energy_kwh"] == 20.0  # 20 kW average for one hour
    assert s["status_share"] == {"running": 0.6667, "idle": 0.3333}
    assert repo.stats("A", datetime(2027, 1, 1)) is None


def test_recent_window_is_oldest_first(repo):
    repo.insert_readings([reading("A", m) for m in range(10)])
    w = repo.recent_window("A", 4)
    assert [r.ts.minute for r in w] == [6, 7, 8, 9]


def test_anomaly_insert_skips_duplicates(repo):
    r = reading("A", 1, 90)
    assert repo.insert_anomalies("A", [(r, -0.2)], datetime(2026, 11, 2)) == 1
    assert repo.insert_anomalies("A", [(r, -0.2)], datetime(2026, 11, 2)) == 0
    assert len(repo.anomalies("A")) == 1


def test_writer_flushes_and_keeps_data_on_failure(repo, monkeypatch):
    w = ReadingWriter(repo)
    w.add(reading("A", 0))
    w.add_many([reading("A", 1), reading("A", 2)])
    original = repo.insert_readings
    monkeypatch.setattr(repo, "insert_readings", lambda items: (_ for _ in ()).throw(OSError("db")))
    assert w.flush() == 0
    monkeypatch.setattr(repo, "insert_readings", original)
    assert w.flush() == 3 and w.flush() == 0
    assert len(repo.readings("A", limit=10)) == 3


def test_simulated_data_roundtrip(repo):
    data, _ = simulate(500)
    repo.insert_readings(data)
    assert len(repo.recent_window("Press-01", 1000)) == 500
