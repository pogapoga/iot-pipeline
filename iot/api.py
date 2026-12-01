import secrets
from datetime import timedelta
from functools import lru_cache

from fastapi import Depends, FastAPI, Header, HTTPException, Query

from iot.config import get_settings
from iot.db import Repository, init_db, make_engine
from iot.models import Reading, utcnow

app = FastAPI(title="Factory Data API", version="1.0.0",
              description="REST interface to machine power and status data and detected anomalies.")


@lru_cache
def get_repo() -> Repository:
    engine = make_engine()
    init_db(engine)
    return Repository(engine)


def require_api_key(x_api_key: str = Header(default="")) -> None:
    expected = get_settings().api_key
    if expected and not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(401, "Missing or invalid X-API-Key header.")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/machines")
def machines(repo: Repository = Depends(get_repo)) -> list[dict]:
    """Every machine with its latest reading."""
    return repo.latest_per_machine()


@app.get("/machines/{name}/readings")
def machine_readings(name: str, hours: float = Query(1, gt=0, le=168),
                     limit: int = Query(100, ge=1, le=5000),
                     repo: Repository = Depends(get_repo)) -> list[dict]:
    rows = repo.readings(name, start=utcnow() - timedelta(hours=hours), limit=limit)
    if not rows and name not in repo.machine_names():
        raise HTTPException(404, "Unknown machine.")
    return rows


@app.get("/machines/{name}/stats")
def machine_stats(name: str, hours: float = Query(24, gt=0, le=720),
                  repo: Repository = Depends(get_repo)) -> dict:
    """Average and maximum power, estimated energy (kWh) and the share of time per status."""
    result = repo.stats(name, utcnow() - timedelta(hours=hours))
    if result is None:
        raise HTTPException(404, "No data for this machine in the time range.")
    return result


@app.get("/anomalies")
def anomalies(machine: str | None = None, hours: float = Query(24, gt=0, le=720),
              limit: int = Query(100, ge=1, le=1000),
              repo: Repository = Depends(get_repo)) -> list[dict]:
    return repo.anomalies(machine, utcnow() - timedelta(hours=hours), limit)


@app.post("/readings", status_code=201, dependencies=[Depends(require_api_key)])
def post_reading(reading: Reading, repo: Repository = Depends(get_repo)) -> dict:
    """Lets other systems push a reading (source is stored as 'rest')."""
    reading = reading.model_copy(update={"source": "rest"})
    repo.insert_readings([reading])
    return {"stored": True}
