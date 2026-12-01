"""Simulated machines. Some publish over MQTT, others are exposed through an OPC UA server."""
import asyncio
import json
import logging
import random
from dataclasses import dataclass

from asyncua import Server, ua

from iot.config import get_settings
from iot.models import utcnow

log = logging.getLogger("simulator")
NAMESPACE_URI = "urn:factory:simulator"


@dataclass(frozen=True)
class Profile:
    name: str
    rated_kw: float


PROFILES = [Profile("Press-01", 45.0), Profile("Press-02", 45.0), Profile("Compressor-01", 30.0),
            Profile("Mill-01", 22.0), Profile("Oven-01", 60.0)]


class MachineSim:
    """Status changes randomly (running / idle / fault); power depends on status plus noise.
    Occasionally a short power spike is injected, which is what the anomaly detection must find."""

    def __init__(self, profile: Profile, seed: int = 0, anomaly_prob: float = 0.002):
        self.profile = profile
        self.rng = random.Random(seed)
        self.anomaly_prob = anomaly_prob
        self.status = "running"
        self.spike_left = 0
        self.last_was_anomaly = False  # ground truth, only used in tests

    def step(self) -> tuple[float, str]:
        r, x = self.rng, self.rng.random()
        if self.status == "running":
            self.status = "fault" if x < 0.005 else "idle" if x < 0.025 else "running"
        elif self.status == "idle" and x < 0.05:
            self.status = "running"
        elif self.status == "fault" and x < 0.10:
            self.status = "idle"
        rated = self.profile.rated_kw
        power = {"running": rated * r.uniform(0.6, 0.9),
                 "idle": rated * 0.08 * r.uniform(0.9, 1.1),
                 "fault": rated * 0.02}[self.status]
        self.last_was_anomaly = False
        if self.spike_left > 0:
            self.spike_left -= 1
            power *= 2.5
            self.last_was_anomaly = True
        elif self.status != "fault" and r.random() < self.anomaly_prob:
            self.spike_left = 2  # the spike lasts three readings
            power *= 2.5
            self.last_was_anomaly = True
        return round(power, 2), self.status


class OpcUaSimServer:
    """OPC UA address space: Objects/Machines/<name>/{PowerKW, Status}."""

    def __init__(self, url: str, machines: list[str]):
        self.url, self.machines = url, machines
        self.server = Server()
        self.nodes: dict[str, tuple] = {}

    async def start(self) -> None:
        await self.server.init()
        self.server.set_endpoint(self.url)
        self.server.set_server_name("Factory simulator")
        self.server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        idx = await self.server.register_namespace(NAMESPACE_URI)
        folder = await self.server.nodes.objects.add_object(idx, "Machines")
        for name in self.machines:
            obj = await folder.add_object(idx, name)
            self.nodes[name] = (await obj.add_variable(idx, "PowerKW", 0.0),
                                await obj.add_variable(idx, "Status", "idle"))
        await self.server.start()

    async def update(self, name: str, power_kw: float, status: str) -> None:
        power_node, status_node = self.nodes[name]
        await power_node.write_value(float(power_kw))
        await status_node.write_value(status)

    async def stop(self) -> None:
        await self.server.stop()


def make_mqtt_client(host: str, port: int):
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="factory-simulator")
    client.reconnect_delay_set(1, 10)
    client.connect_async(host, port)  # keeps retrying until the broker is up
    client.loop_start()
    return client


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    sims = {p.name: MachineSim(p, seed=i) for i, p in enumerate(PROFILES)}
    opcua_names = [n for n in sims if n in s.opcua_machines]
    opcua = OpcUaSimServer(s.opcua_url.replace("localhost", "0.0.0.0"), opcua_names)
    await opcua.start()
    mqtt_client = make_mqtt_client(s.mqtt_host, s.mqtt_port)
    log.info("simulating %d machines (OPC UA: %s)", len(sims), ", ".join(opcua_names) or "none")
    try:
        while True:
            for name, sim in sims.items():
                power, status = sim.step()
                if name in opcua_names:
                    await opcua.update(name, power, status)
                else:
                    payload = {"machine": name, "ts": utcnow().isoformat() + "Z",
                               "power_kw": power, "status": status}
                    mqtt_client.publish(f"factory/{name}/telemetry", json.dumps(payload), qos=1)
            await asyncio.sleep(s.sim_interval)
    finally:
        mqtt_client.loop_stop()
        await opcua.stop()


if __name__ == "__main__":
    asyncio.run(main())
