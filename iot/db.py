"""PostgreSQL storage (SQLAlchemy Core, so the same code also runs on SQLite in tests)."""
from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    func,
    insert,
    select,
)
from sqlalchemy.engine import Engine

from iot.config import get_settings
from iot.models import Reading

metadata = MetaData()

readings = Table(
    "readings", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("machine", String(50), nullable=False),
    Column("ts", DateTime, nullable=False),
    Column("power_kw", Float, nullable=False),
    Column("status", String(10), nullable=False),
    Column("source", String(10), nullable=False),
    Index("ix_readings_machine_ts", "machine", "ts"),
    Index("ix_readings_ts", "ts"),
)

anomalies = Table(
    "anomalies", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("machine", String(50), nullable=False),
    Column("ts", DateTime, nullable=False),
    Column("power_kw", Float, nullable=False),
    Column("status", String(10), nullable=False),
    Column("score", Float, nullable=False),  # lower = more unusual
    Column("detected_at", DateTime, nullable=False),
    UniqueConstraint("machine", "ts", name="uq_anomaly_machine_ts"),
    Index("ix_anomalies_ts", "ts"),
)


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or get_settings().database_url, future=True, pool_pre_ping=True)


def init_db(engine: Engine) -> None:
    metadata.create_all(engine)


def _row(r) -> dict:
    return dict(r._mapping)


class Repository:
    def __init__(self, engine: Engine):
        self.engine = engine

    # --- readings ---------------------------------------------------------------------------
    def insert_readings(self, items: list[Reading]) -> None:
        if not items:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(readings), [r.model_dump() for r in items])

    def latest_per_machine(self) -> list[dict]:
        last = select(readings.c.machine, func.max(readings.c.ts).label("ts")).group_by(
            readings.c.machine).subquery()
        q = select(readings).join(last, (readings.c.machine == last.c.machine)
                                  & (readings.c.ts == last.c.ts)).order_by(readings.c.machine)
        with self.engine.connect() as conn:
            seen, out = set(), []
            for r in conn.execute(q):  # two rows with identical ts: keep one
                if r.machine not in seen:
                    seen.add(r.machine)
                    out.append(_row(r))
            return out

    def readings(self, machine: str, start: datetime | None = None, end: datetime | None = None,
                 limit: int = 100) -> list[dict]:
        q = select(readings).where(readings.c.machine == machine)
        if start:
            q = q.where(readings.c.ts >= start)
        if end:
            q = q.where(readings.c.ts <= end)
        with self.engine.connect() as conn:
            return [_row(r) for r in conn.execute(q.order_by(readings.c.ts.desc()).limit(limit))]

    def recent_window(self, machine: str, limit: int) -> list[Reading]:
        """The newest `limit` readings of a machine, oldest first."""
        q = select(readings).where(readings.c.machine == machine).order_by(
            readings.c.ts.desc()).limit(limit)
        with self.engine.connect() as conn:
            rows = [Reading(**{k: v for k, v in _row(r).items() if k != "id"})
                    for r in conn.execute(q)]
        return rows[::-1]

    def machine_names(self) -> list[str]:
        with self.engine.connect() as conn:
            return [r[0] for r in conn.execute(
                select(readings.c.machine).distinct().order_by(readings.c.machine))]

    def stats(self, machine: str, since: datetime) -> dict | None:
        where = (readings.c.machine == machine) & (readings.c.ts >= since)
        with self.engine.connect() as conn:
            n, avg, mx, first, last = conn.execute(select(
                func.count(), func.avg(readings.c.power_kw), func.max(readings.c.power_kw),
                func.min(readings.c.ts), func.max(readings.c.ts)).where(where)).one()
            if not n:
                return None
            shares = {s: c for s, c in conn.execute(
                select(readings.c.status, func.count()).where(where).group_by(readings.c.status))}
        hours = (last - first).total_seconds() / 3600
        return {"machine": machine, "samples": n, "avg_power_kw": round(avg, 3),
                "max_power_kw": mx, "energy_kwh": round(avg * hours, 3),
                "first_ts": first, "last_ts": last,
                "status_share": {s: round(c / n, 4) for s, c in shares.items()}}

    # --- anomalies --------------------------------------------------------------------------
    def insert_anomalies(self, machine: str, found: list[tuple[Reading, float]],
                         detected_at: datetime) -> int:
        """Stores new anomalies; (machine, ts) pairs that are already stored are skipped."""
        if not found:
            return 0
        with self.engine.begin() as conn:
            existing = {r[0] for r in conn.execute(select(anomalies.c.ts).where(
                (anomalies.c.machine == machine)
                & (anomalies.c.ts >= min(r.ts for r, _ in found))))}
            rows = [{"machine": machine, "ts": r.ts, "power_kw": r.power_kw, "status": r.status,
                     "score": float(s), "detected_at": detected_at}
                    for r, s in found if r.ts not in existing]
            if rows:
                conn.execute(insert(anomalies), rows)
        return len(rows)

    def anomalies(self, machine: str | None = None, since: datetime | None = None,
                  limit: int = 100) -> list[dict]:
        q = select(anomalies)
        if machine:
            q = q.where(anomalies.c.machine == machine)
        if since:
            q = q.where(anomalies.c.ts >= since)
        with self.engine.connect() as conn:
            return [_row(r) for r in conn.execute(q.order_by(anomalies.c.ts.desc()).limit(limit))]


if __name__ == "__main__":  # used by the one-shot "migrate" service in docker-compose
    init_db(make_engine())
    print("tables ready")
