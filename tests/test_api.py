from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from iot import api
from iot.models import Reading, utcnow


@pytest.fixture
def client(repo, monkeypatch):
    api.app.dependency_overrides[api.get_repo] = lambda: repo
    monkeypatch.delenv("API_KEY", raising=False)
    now = utcnow()
    repo.insert_readings([
        Reading(machine="Press-01", ts=now - timedelta(minutes=m), power_kw=30 + m,
                status="running", source="mqtt") for m in range(10)])
    repo.insert_anomalies("Press-01", [(Reading(machine="Press-01", ts=now - timedelta(minutes=2),
                                                power_kw=90, status="running"), -0.3)], now)
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_health_and_machines(client):
    assert client.get("/health").json() == {"status": "ok"}
    machines = client.get("/machines").json()
    assert len(machines) == 1 and machines[0]["machine"] == "Press-01"


def test_readings_and_404(client):
    assert len(client.get("/machines/Press-01/readings?limit=5").json()) == 5
    assert client.get("/machines/Nope/readings").status_code == 404
    assert client.get("/machines/Press-01/readings?hours=0").status_code == 422


def test_stats(client):
    s = client.get("/machines/Press-01/stats?hours=1").json()
    assert s["samples"] == 10 and s["status_share"] == {"running": 1.0}
    assert client.get("/machines/Nope/stats").status_code == 404


def test_anomalies(client):
    a = client.get("/anomalies?machine=Press-01").json()
    assert len(a) == 1 and a[0]["power_kw"] == 90
    assert client.get("/anomalies?machine=Other").json() == []


def test_post_reading(client):
    body = {"machine": "External-01", "power_kw": 12.5, "status": "idle", "source": "mqtt"}
    assert client.post("/readings", json=body).status_code == 201
    stored = client.get("/machines/External-01/readings").json()
    assert stored[0]["source"] == "rest"  # the API always stamps its own source
    assert client.post("/readings", json={**body, "power_kw": -1}).status_code == 422


def test_post_requires_api_key_when_configured(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    body = {"machine": "X", "power_kw": 1, "status": "idle"}
    assert client.post("/readings", json=body).status_code == 401
    assert client.post("/readings", json=body, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/readings", json=body, headers={"X-API-Key": "secret"}).status_code == 201
