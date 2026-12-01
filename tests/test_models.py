import json

import pytest
from pydantic import ValidationError

from iot.models import Reading, machine_from_topic
from iot.mqtt_ingest import parse_mqtt_message


def test_machine_from_topic():
    assert machine_from_topic("factory/Press-01/telemetry") == "Press-01"
    assert machine_from_topic("other/Press-01/telemetry") is None


def test_parse_valid_message():
    payload = json.dumps({"machine": "Press-01", "power_kw": 31.5, "status": "running",
                          "ts": "2026-11-01T10:00:00Z"}).encode()
    r = parse_mqtt_message("factory/Press-01/telemetry", payload)
    assert r.machine == "Press-01" and r.source == "mqtt" and r.ts.tzinfo is None
    assert r.ts.hour == 10


def test_machine_defaults_to_topic():
    r = parse_mqtt_message("factory/Mill-01/telemetry", b'{"power_kw": 1.5, "status": "idle"}')
    assert r.machine == "Mill-01"


@pytest.mark.parametrize("payload", [
    b"not json", b"[1, 2]", b'{"power_kw": -5, "status": "running"}',
    b'{"power_kw": 5, "status": "exploding"}', b'{"power_kw": "abc", "status": "idle"}',
    b'{"power_kw": NaN, "status": "idle"}', b'{"status": "idle"}',
])
def test_invalid_messages_are_dropped(payload):
    assert parse_mqtt_message("factory/Mill-01/telemetry", payload) is None


def test_unknown_topic_without_machine_is_dropped():
    assert parse_mqtt_message("x/y", b'{"power_kw": 1, "status": "idle"}') is None


def test_machine_name_validation():
    with pytest.raises(ValidationError):
        Reading(machine="../../etc", power_kw=1, status="idle")
