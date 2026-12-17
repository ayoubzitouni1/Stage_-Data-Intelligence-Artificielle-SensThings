"""Per-device event timeline — one chronological, human-readable stream.

Merges everything that happens to a device into typed entries:
  telemetry — summarized samples (throttled: 1 entry per minute max,
              full telemetry lives in the trajectory/dataset, not here)
  anomaly   — every detected anomaly
  status    — online/offline & health transitions
  risk      — risk-level changes (info → elevated → critical)

The timeline answers the investigator's question: "what happened to this
device today, in order?" — it is a VIEW built from existing data, not a new
source of truth.
"""

from collections import deque
from datetime import datetime

from pydantic import BaseModel, Field

from app.services.anomaly.events import AnomalyEvent, TelemetryEvent


class TimelineEntry(BaseModel):
    t: datetime
    kind: str  # telemetry | anomaly | status | risk
    title: str
    detail: str = ""
    severity: str | None = None
    data: dict = Field(default_factory=dict)


class TimelineBuilder:
    def __init__(self, max_entries: int = 500, telemetry_every_s: float = 60.0):
        self.max_entries = max_entries
        self.telemetry_every_s = telemetry_every_s
        self._timelines: dict[str, deque] = {}
        self._last_telemetry_entry: dict[str, datetime] = {}
        self._last_health: dict[str, bool] = {}

    def _tl(self, device_id: str) -> deque:
        tl = self._timelines.get(device_id)
        if tl is None:
            tl = deque(maxlen=self.max_entries)
            self._timelines[device_id] = tl
        return tl

    # ── Feeders ──

    def add_telemetry(self, event: TelemetryEvent) -> None:
        dev = event.device_id
        healthy = event.device_status == "ok" and event.app_status in ("ok", "unstable_internet")

        # Health transitions always get an entry.
        prev_health = self._last_health.get(dev)
        if prev_health is not None and prev_health != healthy:
            self._tl(dev).append(TimelineEntry(
                t=event.timestamp, kind="status",
                title="État sain rétabli" if healthy else "Appareil en dysfonctionnement",
                detail=f"device_status={event.device_status}, app_status={event.app_status}",
                severity=None if healthy else "medium",
            ))
        self._last_health[dev] = healthy

        # Throttled telemetry summaries.
        last = self._last_telemetry_entry.get(dev)
        if last is None or (event.timestamp - last).total_seconds() >= self.telemetry_every_s:
            pos = f"({event.position.x:.1f}, {event.position.y:.1f})" if event.position else "—"
            batt = f"{event.mobile_battery_level}%" if event.mobile_battery_level is not None else "—"
            self._tl(dev).append(TimelineEntry(
                t=event.timestamp, kind="telemetry",
                title="Télémétrie",
                detail=f"position {pos} · batterie {batt}",
                data={"x": event.position.x if event.position else None,
                      "y": event.position.y if event.position else None,
                      "battery": event.mobile_battery_level},
            ))
            self._last_telemetry_entry[dev] = event.timestamp

    def add_anomaly(self, anomaly: AnomalyEvent) -> None:
        self._tl(anomaly.device_id).append(TimelineEntry(
            t=anomaly.detected_at, kind="anomaly",
            title=anomaly.title,
            detail=anomaly.message,
            severity=anomaly.severity.value,
            data={"rule_id": anomaly.rule_id, "anomaly_id": anomaly.id},
        ))

    def add_risk_change(self, device_id: str, t: datetime, old_level: str, new_level: str, risk: float) -> None:
        self._tl(device_id).append(TimelineEntry(
            t=t, kind="risk",
            title=f"Risque {old_level} → {new_level}",
            detail=f"Risk score {risk:.0f}/100",
            severity="high" if new_level == "critical" else ("medium" if new_level == "elevated" else None),
            data={"risk": risk, "level": new_level},
        ))

    # ── Readers ──

    def get(self, device_id: str, limit: int = 100) -> list[TimelineEntry]:
        tl = self._timelines.get(device_id)
        if not tl:
            return []
        return list(tl)[-limit:]

    def device_ids(self) -> list[str]:
        return list(self._timelines.keys())

    def remove(self, device_id: str) -> None:
        self._timelines.pop(device_id, None)
        self._last_telemetry_entry.pop(device_id, None)
        self._last_health.pop(device_id, None)

    def clear(self) -> None:
        self._timelines.clear()
        self._last_telemetry_entry.clear()
        self._last_health.clear()
