"""Storage abstraction for the anomaly engine.

Two protocols decouple the engine from MongoDB:

  AnomalyRepository — where detected anomalies are persisted/read
  TelemetrySource   — where telemetry events + zones come from

The in-memory implementations below power the demo and the tests (no DB
needed). The MongoDB implementations live in app/services/anomaly_bridge.py
and are drop-in replacements — swapping them is a one-line change in the
worker. See backend_docs/anomaly-engine.md § "Brancher la vraie base".
"""

from datetime import datetime
from typing import Protocol, Sequence, runtime_checkable

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent, ZoneDef


@runtime_checkable
class AnomalyRepository(Protocol):
    async def save(self, anomalies: Sequence[AnomalyEvent]) -> None: ...

    async def list(
        self,
        *,
        client_id: str | None = None,
        device_id: str | None = None,
        severity: Severity | None = None,
        status: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AnomalyEvent]: ...

    async def update_status(self, anomaly_id: str, status: str) -> bool: ...


@runtime_checkable
class TelemetrySource(Protocol):
    async def fetch_events(
        self, since: datetime, until: datetime, limit: int = 500
    ) -> list[TelemetryEvent]: ...

    async def load_zones(self) -> list[ZoneDef]: ...


# ── In-memory implementations (demo / tests / no-DB development) ────────────


class InMemoryAnomalyRepository:
    """Keeps anomalies in a plain list. Same interface as the Mongo repo."""

    def __init__(self) -> None:
        self._anomalies: list[AnomalyEvent] = []

    async def save(self, anomalies: Sequence[AnomalyEvent]) -> None:
        self._anomalies.extend(anomalies)

    async def list(
        self,
        *,
        client_id: str | None = None,
        device_id: str | None = None,
        severity: Severity | None = None,
        status: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AnomalyEvent]:
        results = [
            a for a in self._anomalies
            if (client_id is None or a.client_id == client_id)
            and (device_id is None or a.device_id == device_id)
            and (severity is None or a.severity == severity)
            and (status is None or a.status == status)
            and (since is None or a.detected_at >= since)
            and (until is None or a.detected_at <= until)
        ]
        results.sort(key=lambda a: a.detected_at, reverse=True)
        return results[offset : offset + limit]

    async def update_status(self, anomaly_id: str, status: str) -> bool:
        for a in self._anomalies:
            if a.id == anomaly_id:
                a.status = status
                return True
        return False

    def clear(self) -> None:
        self._anomalies.clear()

    def __len__(self) -> int:
        return len(self._anomalies)


class InMemoryTelemetrySource:
    """Serves a pre-seeded list of events/zones (tests & offline development)."""

    def __init__(
        self,
        events: list[TelemetryEvent] | None = None,
        zones: list[ZoneDef] | None = None,
    ) -> None:
        self.events: list[TelemetryEvent] = list(events or [])
        self.zones: list[ZoneDef] = list(zones or [])

    async def fetch_events(
        self, since: datetime, until: datetime, limit: int = 500
    ) -> list[TelemetryEvent]:
        selected = [e for e in self.events if since < e.timestamp <= until]
        selected.sort(key=lambda e: e.timestamp)
        return selected[:limit]

    async def load_zones(self) -> list[ZoneDef]:
        return list(self.zones)
