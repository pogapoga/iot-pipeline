"""Collector: MQTT subscriber + OPC UA poller -> PostgreSQL, plus the periodic anomaly job."""
import asyncio
import logging
import signal

from iot.anomaly import AnomalyJob
from iot.config import get_settings
from iot.db import Repository, make_engine
from iot.mqtt_ingest import MqttSubscriber
from iot.opcua_client import OpcUaPoller
from iot.writer import ReadingWriter

log = logging.getLogger("collector")


async def every(seconds: float, func, stop: asyncio.Event) -> None:
    """Runs func (sync or async) periodically; errors are logged and never end the loop."""
    while not stop.is_set():
        try:
            result = func()
            if asyncio.iscoroutine(result):
                await result
        except Exception as exc:  # noqa: BLE001
            log.warning("%s failed: %s", getattr(func, "__name__", "task"), exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    repo = Repository(make_engine())
    writer = ReadingWriter(repo)
    mqtt = MqttSubscriber(s.mqtt_host, s.mqtt_port, writer.add)
    poller = OpcUaPoller(s.opcua_url, list(s.opcua_machines))
    job = AnomalyJob(repo, s.anomaly_train_rows, s.anomaly_min_rows, s.anomaly_contamination)

    async def poll_opcua() -> None:
        writer.add_many(await poller.poll())

    async def flush() -> None:
        await asyncio.to_thread(writer.flush)

    async def detect() -> None:
        await asyncio.to_thread(job.run_once)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    mqtt.start()
    tasks = [asyncio.create_task(every(s.poll_interval, poll_opcua, stop)),
             asyncio.create_task(every(1.0, flush, stop)),
             asyncio.create_task(every(s.anomaly_interval, detect, stop))]
    log.info("collector running")
    await stop.wait()
    await asyncio.gather(*tasks)
    mqtt.stop()
    await poller.close()
    writer.flush()


if __name__ == "__main__":
    asyncio.run(main())
