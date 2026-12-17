"""Mongo/simulation adapters for the V3 intelligence layer.

Same role as anomaly_bridge.py for V1/V2: the ONLY place where V3 services
touch Beanie documents. Also hosts SimulatedFrameSource — the stand-in that
fabricates SensorFrames from heartbeat telemetry until the firmware ships
real UWB/BLE/IMU readings. Swapping simulator → firmware will replace exactly
one class here; the localization engine and worker stay untouched.
"""

import logging
from datetime import datetime

from app.models.correlated_incident import CorrelatedIncidentDoc
from app.models.position_fix import PositionFix
from app.models.twin_snapshot import TwinSnapshotDoc
from app.models.anomaly import Anomaly
from app.services.analytics.correlation.models import CorrelatedIncident
from app.services.analytics.digital_twin.models import TwinSnapshot
from app.services.anomaly.events import TelemetryEvent
from app.services.anomaly_bridge import document_to_anomaly
from app.services.localization.models import (
    LocalizationConfig,
    PositionEstimate,
    SensorFrame,
)
from app.services.localization.simulator import RoomSimulator

logger = logging.getLogger(__name__)


# ── Mappers ──────────────────────────────────────────────────────────────────


def estimate_to_document(e: PositionEstimate, *, client_id: str, org_unit_id: str | None) -> PositionFix:
    return PositionFix(
        client_id=client_id,
        device_id=e.device_id,
        org_unit_id=org_unit_id,
        x=e.position.x,
        y=e.position.y,
        confidence=e.confidence,
        error_m=e.error_m,
        accuracy_m=e.accuracy_m,
        heading_deg=e.heading_deg,
        speed_mps=e.speed_mps,
        accel_mps2=e.accel_mps2,
        method=e.method,
        sources=e.sources,
        timestamp=e.timestamp,
    )


def incident_to_document(i: CorrelatedIncident) -> CorrelatedIncidentDoc:
    dump = i.model_dump(mode="json")
    return CorrelatedIncidentDoc(
        id=i.id,
        client_id=dump.get("client_id") or "",
        org_unit_id=dump.get("org_unit_id"),
        kind=dump.get("kind", "sequence"),
        pattern_id=dump.get("pattern_id"),
        device_ids=dump.get("device_ids", []),
        score=dump.get("score", 0.0),
        severity=dump.get("severity", "medium"),
        title=dump.get("title", ""),
        message=dump.get("message", ""),
        evidence=[e if isinstance(e, dict) else {"id": str(e)} for e in dump.get("evidence", [])],
        window_start=i.window_start,
        window_end=i.window_end,
        detected_at=i.detected_at,
        details=dump.get("details", {}) or {},
    )


# ── Simulated sensor source (until the firmware sends real frames) ───────────


class SimulatedFrameSource:
    """Fabricates one SensorFrame per TelemetryEvent.

    Each device gets a deterministic simulated walk (seeded by its id) whose
    frames are re-stamped with the REAL event timestamps — so positions are
    synthetic but the timing, device identity and org context are genuine.
    Devices whose firmware flags say "immobile" get the static profile, so
    the simulation stays coherent with the real mobility signal.
    """

    def __init__(self, config: LocalizationConfig, chunk_s: float = 600.0):
        self.config = config
        self.chunk_s = chunk_s
        self._pending: dict[str, list[SensorFrame]] = {}

    def _profile(self, event: TelemetryEvent) -> str:
        if event.mobile is True:
            return "invigilator"
        if event.mobile is False:
            return "static"
        return "wanderer"

    def frame_for(self, event: TelemetryEvent) -> SensorFrame:
        queue = self._pending.get(event.device_id)
        if not queue:
            sim = RoomSimulator(
                config=self.config,
                seed=abs(hash(event.device_id)) % (2**31),
                hz=1.0,
            )
            frames, _truth = sim.generate(
                event.device_id,
                duration_s=self.chunk_s,
                profile=self._profile(event),
                client_id=event.client_id,
                org_unit_id=event.org_unit_id,
            )
            queue = frames
            self._pending[event.device_id] = queue
        frame = queue.pop(0)
        # Re-stamp with the real event's time/context.
        return frame.model_copy(update={
            "timestamp": event.timestamp,
            "client_id": event.client_id,
            "org_unit_id": event.org_unit_id,
        })


# ── Mongo store ──────────────────────────────────────────────────────────────


class MongoV3Store:
    """Persistence for V3 outputs + reads the V3 worker needs."""

    async def save_estimates(
        self, estimates: list[tuple[PositionEstimate, str, str | None]]
    ) -> None:
        """estimates = [(estimate, client_id, org_unit_id)]"""
        if not estimates:
            return
        await PositionFix.insert_many([
            estimate_to_document(e, client_id=c, org_unit_id=o) for e, c, o in estimates
        ])

    async def save_incidents(self, incidents: list[CorrelatedIncident]) -> None:
        if not incidents:
            return
        docs = [incident_to_document(i) for i in incidents]
        for doc in docs:
            # Upsert-by-id: the correlation engine dedups, but a worker crash
            # between feed and save may replay a window.
            existing = await CorrelatedIncidentDoc.get(doc.id)
            if existing is None:
                await doc.insert()

    async def save_twin_snapshot(self, snapshot: TwinSnapshot, *, client_id: str) -> None:
        await TwinSnapshotDoc(
            client_id=client_id,
            room_id=snapshot.room_id,
            seq=snapshot.seq,
            taken_at=snapshot.taken_at,
            state=snapshot.state,
        ).insert()

    async def load_anomalies_since(self, since: datetime, limit: int = 2000):
        """New anomalies for the correlation engine, oldest first."""
        docs = (
            await Anomaly.find(Anomaly.created_at > since)
            .sort("+created_at")
            .limit(limit)
            .to_list()
        )
        events = [document_to_anomaly(d) for d in docs]
        last = docs[-1].created_at if docs else None
        return events, last
