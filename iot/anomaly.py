"""Anomaly detection with scikit-learn's Isolation Forest, one model per machine.

Features per reading: power and a running/idle flag. Power alone is not enough: 40 kW is normal
for a running press and a clear anomaly for an idle one. Fault readings are left out: a fault is
an explicit status event, not a hidden one.

Two safeguards against false alarms. `contamination` is the expected share of anomalies; the
forest always flags about that share, so a reading must in addition have a clearly negative
score (below `score_threshold`), which keeps the detector quiet on clean data. (A "change in
power" feature was tried and removed: normal running/idle switches then look like anomalies.)
"""
import logging
from datetime import datetime

import numpy as np
from sklearn.ensemble import IsolationForest

from iot.db import Repository
from iot.models import Reading, utcnow

log = logging.getLogger("anomaly")


def features(window: list[Reading]) -> np.ndarray:
    power = np.array([r.power_kw for r in window], dtype=float)
    running = np.array([r.status == "running" for r in window], dtype=float)
    return np.column_stack([power, running])


def find_anomalies(window: list[Reading], since: datetime, contamination: float = 0.01,
                   min_rows: int = 300, seed: int = 0,
                   score_threshold: float = -0.03) -> list[tuple[Reading, float]]:
    """Fits a model on the window and returns (reading, score) for unusual readings newer than
    `since`. Lower score = more unusual."""
    window = [r for r in window if r.status in ("running", "idle")]
    if len(window) < min_rows:
        return []
    x = features(window)
    model = IsolationForest(n_estimators=200, contamination=contamination,
                            random_state=seed).fit(x)
    scores = model.decision_function(x)
    flagged = (model.predict(x) == -1) & (scores < score_threshold)
    return [(r, float(s)) for r, s, f in zip(window, scores, flagged) if f and r.ts > since]


class AnomalyJob:
    def __init__(self, repo: Repository, train_rows: int = 5000, min_rows: int = 300,
                 contamination: float = 0.01):
        self.repo, self.train_rows = repo, train_rows
        self.min_rows, self.contamination = min_rows, contamination
        self.checked_until: dict[str, datetime] = {}

    def run_once(self) -> int:
        """Checks the readings that arrived since the previous run; returns how many are new."""
        now, total = utcnow(), 0
        for machine in self.repo.machine_names():
            window = self.repo.recent_window(machine, self.train_rows)
            if not window:
                continue
            since = self.checked_until.get(machine, datetime.min)  # first run: whole window
            found = find_anomalies(window, since, self.contamination, self.min_rows)
            total += self.repo.insert_anomalies(machine, found, now)
            self.checked_until[machine] = window[-1].ts
        if total:
            log.info("stored %d new anomalies", total)
        return total
