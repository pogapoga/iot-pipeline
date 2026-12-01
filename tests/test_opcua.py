"""End-to-end OPC UA test: a real server and a real client over a local socket."""
import pytest

from iot.opcua_client import OpcUaPoller
from iot.simulator import OpcUaSimServer

URL = "opc.tcp://127.0.0.1:48410/factory"


@pytest.fixture
async def server():
    srv = OpcUaSimServer(URL, ["Oven-01", "Compressor-01"])
    await srv.start()
    yield srv
    await srv.stop()


async def test_poller_reads_values_written_by_the_server(server):
    poller = OpcUaPoller(URL, ["Oven-01", "Compressor-01"])
    try:
        await server.update("Oven-01", 41.5, "running")
        await server.update("Compressor-01", 2.4, "idle")
        got = {r.machine: r for r in await poller.poll()}
        assert got["Oven-01"].power_kw == 41.5 and got["Oven-01"].status == "running"
        assert got["Compressor-01"].status == "idle" and got["Oven-01"].source == "opcua"
        await server.update("Oven-01", 55.0, "running")  # a second poll sees the new value
        assert {r.machine: r.power_kw for r in await poller.poll()}["Oven-01"] == 55.0
    finally:
        await poller.close()


async def test_poller_reconnects_after_server_restart():
    first = OpcUaSimServer(URL, ["Oven-01"])
    await first.start()
    poller = OpcUaPoller(URL, ["Oven-01"])
    second = None
    try:
        assert len(await poller.poll()) == 1
        await first.stop()
        with pytest.raises(Exception):  # noqa: B017
            await poller.poll()
        assert poller.client is None  # the session was dropped; the next poll reconnects
        second = OpcUaSimServer(URL, ["Oven-01"])  # a restarted machine controller
        await second.start()
        assert len(await poller.poll()) == 1
    finally:
        await poller.close()
        if second:
            await second.stop()
