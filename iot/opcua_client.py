import logging

from asyncua import Client

from iot.models import Reading, utcnow
from iot.simulator import NAMESPACE_URI

log = logging.getLogger("opcua")


class OpcUaPoller:
    """Keeps one OPC UA session open and reads PowerKW and Status of the given machines."""

    def __init__(self, url: str, machines: list[str]):
        self.url, self.machines = url, machines
        self.client: Client | None = None
        self.nodes: dict[str, tuple] = {}

    async def _connect(self) -> None:
        client = Client(url=self.url, timeout=5)
        await client.connect()
        idx = await client.get_namespace_index(NAMESPACE_URI)
        for name in self.machines:
            obj = await client.nodes.objects.get_child([f"{idx}:Machines", f"{idx}:{name}"])
            self.nodes[name] = (await obj.get_child(f"{idx}:PowerKW"),
                                await obj.get_child(f"{idx}:Status"))
        self.client = client
        log.info("OPC UA connected: %s", self.url)

    async def poll(self) -> list[Reading]:
        if self.client is None:
            await self._connect()
        try:
            out = []
            for name, (power_node, status_node) in self.nodes.items():
                out.append(Reading(machine=name, ts=utcnow(), source="opcua",
                                   power_kw=max(0.0, float(await power_node.read_value())),
                                   status=str(await status_node.read_value())))
            return out
        except Exception:
            await self.close()  # reconnect on the next poll
            raise

    async def close(self) -> None:
        client, self.client, self.nodes = self.client, None, {}
        if client is not None:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - the connection may already be gone
                pass
