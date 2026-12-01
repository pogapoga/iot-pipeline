import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    mqtt_host: str
    mqtt_port: int
    opcua_url: str
    opcua_machines: tuple[str, ...]  # machines that are read via OPC UA; all others use MQTT
    sim_interval: float
    poll_interval: float
    anomaly_interval: float
    anomaly_train_rows: int
    anomaly_min_rows: int
    anomaly_contamination: float
    api_key: str


def get_settings() -> Settings:
    machines = os.getenv("OPCUA_MACHINES", "Compressor-01,Oven-01")
    return Settings(
        database_url=os.getenv("DATABASE_URL", "postgresql+psycopg://iot:iot@localhost:5432/iot"),
        mqtt_host=os.getenv("MQTT_HOST", "localhost"),
        mqtt_port=int(os.getenv("MQTT_PORT", "1883")),
        opcua_url=os.getenv("OPCUA_URL", "opc.tcp://localhost:4840/factory"),
        opcua_machines=tuple(m.strip() for m in machines.split(",") if m.strip()),
        sim_interval=float(os.getenv("SIM_INTERVAL", "2")),
        poll_interval=float(os.getenv("POLL_INTERVAL", "2")),
        anomaly_interval=float(os.getenv("ANOMALY_INTERVAL", "60")),
        anomaly_train_rows=int(os.getenv("ANOMALY_TRAIN_ROWS", "5000")),
        anomaly_min_rows=int(os.getenv("ANOMALY_MIN_ROWS", "300")),
        anomaly_contamination=float(os.getenv("ANOMALY_CONTAMINATION", "0.01")),
        api_key=os.getenv("API_KEY", ""),
    )
