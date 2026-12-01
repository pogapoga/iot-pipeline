import json
import logging
from collections.abc import Callable

from pydantic import ValidationError

from iot.models import Reading, machine_from_topic

log = logging.getLogger("mqtt")
TOPIC = "factory/+/telemetry"


def parse_mqtt_message(topic: str, payload: bytes) -> Reading | None:
    """Turns one MQTT message into a Reading; invalid messages are dropped (and logged)."""
    try:
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("payload is not a JSON object")
        data.setdefault("machine", machine_from_topic(topic))
        data["source"] = "mqtt"
        return Reading(**data)
    except (ValueError, ValidationError, TypeError) as exc:
        log.warning("dropping invalid message on %s: %s", topic, str(exc)[:200])
        return None


class MqttSubscriber:
    def __init__(self, host: str, port: int, on_reading: Callable[[Reading], None]):
        import paho.mqtt.client as mqtt

        self.on_reading = on_reading
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="factory-collector")
        self.client.reconnect_delay_set(1, 10)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.host, self.port = host, port

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        log.info("MQTT connected (%s), subscribing to %s", reason_code, TOPIC)
        client.subscribe(TOPIC, qos=1)  # re-subscribe after every reconnect

    def _on_message(self, client, userdata, msg) -> None:
        reading = parse_mqtt_message(msg.topic, msg.payload)
        if reading:
            self.on_reading(reading)

    def start(self) -> None:
        self.client.connect_async(self.host, self.port)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()
