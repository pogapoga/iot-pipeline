import logging
import threading

from iot.db import Repository
from iot.models import Reading

log = logging.getLogger("writer")


class ReadingWriter:
    """Collects readings from the MQTT thread and the OPC UA poller and inserts them in batches."""

    def __init__(self, repo: Repository, max_buffer: int = 10_000):
        self.repo, self.max_buffer = repo, max_buffer
        self._buf: list[Reading] = []
        self._lock = threading.Lock()

    def add(self, reading: Reading) -> None:
        with self._lock:
            self._buf.append(reading)

    def add_many(self, items: list[Reading]) -> None:
        with self._lock:
            self._buf.extend(items)

    def flush(self) -> int:
        with self._lock:
            batch, self._buf = self._buf, []
        if not batch:
            return 0
        try:
            self.repo.insert_readings(batch)
        except Exception:  # noqa: BLE001 - keep the data and retry on the next flush
            log.exception("insert failed, keeping %d readings in the buffer", len(batch))
            with self._lock:
                self._buf = (batch + self._buf)[-self.max_buffer:]
            return 0
        return len(batch)
