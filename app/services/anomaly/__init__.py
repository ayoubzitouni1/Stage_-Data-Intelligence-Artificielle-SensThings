"""T3-Shield anomaly detection engine.

Pure-Python core: this package has ZERO dependencies on MongoDB, Redis or
app.config, so it can run (and be tested) without any infrastructure. The
Mongo/Redis integration lives in `app.services.anomaly_bridge` and
`app.workers.anomaly_engine`.

Layout:
  events.py      — telemetry & anomaly event schemas (Pydantic)
  config.py      — engine thresholds (AnomalyEngineConfig)
  geometry.py    — distance / speed / heading / point-in-polygon helpers
  state.py       — per-device in-memory sliding-window state
  rules/         — one module per rule family (connectivity, movement, ...)
  detectors.py   — BaseMLDetector hook for future ML models
  engine.py      — AnomalyEngine orchestrator (cooldowns, rule registry)
  repository.py  — storage/source protocols + in-memory implementations
"""

from app.services.anomaly.config import AnomalyEngineConfig
from app.services.anomaly.engine import AnomalyEngine
from app.services.anomaly.events import (
    AnomalyEvent,
    Position,
    Severity,
    TelemetryEvent,
    ZoneDef,
)

__all__ = [
    "AnomalyEngine",
    "AnomalyEngineConfig",
    "AnomalyEvent",
    "Position",
    "Severity",
    "TelemetryEvent",
    "ZoneDef",
]
