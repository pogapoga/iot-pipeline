# Connecting Simulated Machines to IT Systems (IoT)

A data pipeline from acquisition to analysis. Simulated machines send power and status data via
**MQTT** or **OPC UA** to a Python service that stores it in **PostgreSQL**. An energy dashboard
in **Grafana**, a **REST interface** for other systems and **anomaly detection** with
**scikit-learn** sit on top. Everything runs with one `docker compose up`.

```
 simulator ──MQTT──► Mosquitto ──► collector ──► PostgreSQL ◄── Grafana (dashboard)
     │                              ▲   │             ▲
     └──OPC UA server ──(polled)────┘   └ anomaly job ┘◄── REST API (FastAPI)
```

| Service | What it does |
|---|---|
| `simulator` | 5 machines (presses, compressor, mill, oven) with a status model (running / idle / fault), power noise and injected power spikes. Three publish JSON to MQTT topics `factory/<machine>/telemetry`; two (`OPCUA_MACHINES`) are nodes of an OPC UA server (`Objects/Machines/<name>/PowerKW, Status`). |
| `collector` | Subscribes to MQTT (re-subscribes after reconnects), polls the OPC UA server (reconnects after errors), validates every reading with Pydantic (invalid messages are dropped and logged), writes in batches (data is kept in the buffer if the database is down), and runs the anomaly job every minute. |
| `api` | REST interface, see below. |
| `grafana` | Provisioned data source and dashboard: power per machine, energy (kWh) per machine, status share, detected anomalies. |
| `migrate` | One-shot service that creates the tables. |

## Run
```bash
docker compose up --build
```
- Dashboard: http://localhost:3000 (data appears after a few seconds; anomalies after about a minute)
- API docs: http://localhost:8000/docs

## REST API
| Method | Path | Purpose |
|---|---|---|
| GET | `/machines` | all machines with their latest reading |
| GET | `/machines/{name}/readings?hours=1&limit=100` | recent readings |
| GET | `/machines/{name}/stats?hours=24` | average/max power, energy (kWh), share of time per status |
| GET | `/anomalies?machine=&hours=24` | detected anomalies |
| POST | `/readings` | other systems can push a reading (header `X-API-Key`, set in compose) |

```bash
curl localhost:8000/machines
curl -X POST localhost:8000/readings -H 'X-API-Key: dev-key' -H 'content-type: application/json' \
  -d '{"machine": "External-01", "power_kw": 12.5, "status": "idle"}'
```

## Anomaly detection
One Isolation Forest per machine, trained on its last 5000 readings, using power and a
running/idle flag (40 kW is normal for a running press, but an anomaly for an idle one). Fault
readings are excluded because a fault is an explicit status event. Two safeguards keep it quiet
on clean data: the expected anomaly share (`ANOMALY_CONTAMINATION`, 1 %) and a minimum score.
A "change in power" feature was tried and removed: normal running/idle switches then look like
anomalies. New anomalies are stored once (unique machine + timestamp) and shown in Grafana.

On the simulated data (injected spikes of 2.5x power for three readings, 4 runs of 4000
readings) it found all injected spikes with no false alarms, and flagged nothing on clean data.
Note that the settings were tuned on the same simulator, so real machines will need re-tuning.

## Tests
```bash
pip install -r requirements-dev.txt
pytest -q
```
35 tests: message parsing and validation, simulator, database queries, anomaly detection quality,
REST API (including API key), and an end-to-end OPC UA test with a real server and client.
The MQTT broker and Postgres/Grafana are not part of the unit tests; the compose stack covers them.

## Limitations
- Anonymous MQTT without TLS and OPC UA without security: development setup only.
- Timestamps of OPC UA readings are the poll time, not the source timestamp.
- Energy is estimated as average power x time span, which is accurate only when readings are
  evenly spaced.
- The Grafana dashboard and the container setup were not run in the environment where this was
  written; if a panel is empty, check the data source under Connections in Grafana first.
