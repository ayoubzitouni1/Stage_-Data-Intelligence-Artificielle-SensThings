"""DigitalTwin — the live in-memory state machine of every room.

Apply methods are the single write path: each one mutates the Room state AND
appends a TwinEvent to the journal (when recording), which is what makes
replay exact — the ReplayEngine re-applies the same events through the same
code. No wall-clock reads: state time = event time, so replay and live agree.
"""

from collections import deque
from datetime import datetime

from app.services.analytics.digital_twin.models import (
    Candidate,
    Incident,
    PathPoint,
    Room,
    TwinDevice,
    TwinEvent,
    TwinSnapshot,
)
from app.services.anomaly.events import AnomalyEvent, TelemetryEvent, ZoneDef
from app.services.localization.models import PositionEstimate

MAX_PATH_POINTS = 300
MAX_INCIDENTS = 200


class DigitalTwin:
    def __init__(self, record: bool = True):
        self._rooms: dict[str, Room] = {}
        self._journal: list[TwinEvent] = []
        self._record = record
        self._seq: dict[str, int] = {}

    # ── Room setup ──

    def configure_room(
        self,
        room_id: str,
        name: str = "",
        width_m: float = 20.0,
        height_m: float = 12.0,
        zones: list[ZoneDef] | None = None,
    ) -> Room:
        room = self._rooms.get(room_id)
        if room is None:
            room = Room(id=room_id, name=name or room_id, width_m=width_m, height_m=height_m)
            self._rooms[room_id] = room
        else:
            room.name = name or room.name
            room.width_m = width_m
            room.height_m = height_m
        if zones is not None:
            room.zones = [z for z in zones if z.org_unit_id in (None, room_id)]
        return room

    def _room(self, room_id: str) -> Room:
        return self._rooms.get(room_id) or self.configure_room(room_id)

    def _device(self, room: Room, device_id: str) -> TwinDevice:
        dev = room.devices.get(device_id)
        if dev is None:
            dev = TwinDevice(device_id=device_id)
            room.devices[device_id] = dev
        return dev

    def _log(self, event: TwinEvent) -> None:
        if self._record:
            self._journal.append(event)

    # ── Apply (the only write path) ──

    def apply_position(self, room_id: str, estimate: PositionEstimate) -> None:
        room = self._room(room_id)
        dev = self._device(room, estimate.device_id)
        dev.position = estimate.position
        dev.confidence = estimate.confidence
        dev.error_m = estimate.error_m
        dev.speed_mps = estimate.speed_mps
        dev.heading_deg = estimate.heading_deg
        dev.last_seen = estimate.timestamp
        if dev.status == "unknown":
            dev.status = "online"
        dev.path.append(
            PathPoint(
                t=estimate.timestamp,
                x=estimate.position.x,
                y=estimate.position.y,
                speed_mps=estimate.speed_mps,
            )
        )
        if len(dev.path) > MAX_PATH_POINTS:
            del dev.path[: len(dev.path) - MAX_PATH_POINTS]
        room.updated_at = estimate.timestamp
        self._log(TwinEvent(t=estimate.timestamp, room_id=room_id, kind="position",
                            payload=estimate.model_dump(mode="json")))

    def apply_telemetry(self, event: TelemetryEvent) -> None:
        room_id = event.org_unit_id or "unassigned"
        room = self._room(room_id)
        dev = self._device(room, event.device_id)
        healthy = event.device_status == "ok" and event.app_status in ("ok", "unstable_internet")
        dev.status = "online" if healthy else "offline" if event.device_status == "offline" else "online"
        if event.mobile_battery_level is not None:
            dev.battery_pct = float(event.mobile_battery_level)
        dev.last_seen = event.timestamp
        room.updated_at = event.timestamp
        self._log(TwinEvent(t=event.timestamp, room_id=room_id, kind="telemetry", payload={
            "device_id": event.device_id,
            "device_status": event.device_status,
            "app_status": event.app_status,
            "mobile_battery_level": event.mobile_battery_level,
            "timestamp": event.timestamp.isoformat(),
        }))

    def apply_anomaly(self, anomaly: AnomalyEvent, position=None) -> None:
        room_id = anomaly.org_unit_id or "unassigned"
        room = self._room(room_id)
        dev = room.devices.get(anomaly.device_id)
        incident = Incident(
            id=anomaly.id,
            kind="zone" if anomaly.category == "zone" else "anomaly",
            rule_id=anomaly.rule_id,
            device_ids=[anomaly.device_id],
            severity=anomaly.severity.value,
            title=anomaly.title,
            message=anomaly.message,
            t=anomaly.detected_at,
            position=position or (dev.position if dev else None),
        )
        self._add_incident(room, incident)
        self._log(TwinEvent(t=anomaly.detected_at, room_id=room_id, kind="anomaly",
                            payload=incident.model_dump(mode="json")))

    def apply_incident(self, room_id: str, incident: Incident) -> None:
        """Correlated incidents (from the correlation engine) enter here."""
        room = self._room(room_id)
        self._add_incident(room, incident)
        self._log(TwinEvent(t=incident.t, room_id=room_id, kind="anomaly",
                            payload=incident.model_dump(mode="json")))

    def _add_incident(self, room: Room, incident: Incident) -> None:
        if any(i.id == incident.id for i in room.incidents):
            return  # replay/dedup safety
        room.incidents.append(incident)
        if len(room.incidents) > MAX_INCIDENTS:
            del room.incidents[: len(room.incidents) - MAX_INCIDENTS]
        room.updated_at = incident.t

    def apply_risk(self, room_id: str, device_id: str, level: str, score: float,
                   t: datetime) -> None:
        room = self._room(room_id)
        dev = self._device(room, device_id)
        dev.risk_level = level
        dev.risk_score = score
        room.updated_at = t
        self._log(TwinEvent(t=t, room_id=room_id, kind="risk",
                            payload={"device_id": device_id, "level": level, "score": score}))

    def assign_candidate(self, room_id: str, device_id: str, candidate: Candidate,
                         t: datetime) -> None:
        room = self._room(room_id)
        self._device(room, device_id).candidate = candidate
        self._log(TwinEvent(t=t, room_id=room_id, kind="candidate",
                            payload={"device_id": device_id, "candidate": candidate.model_dump()}))

    # ── Read side ──

    def rooms(self) -> list[str]:
        return list(self._rooms)

    def state(self, room_id: str) -> dict | None:
        room = self._rooms.get(room_id)
        return room.model_dump(mode="json") if room else None

    def snapshot(self, room_id: str) -> TwinSnapshot | None:
        room = self._rooms.get(room_id)
        if room is None:
            return None
        seq = self._seq.get(room_id, 0) + 1
        self._seq[room_id] = seq
        return TwinSnapshot(
            room_id=room_id,
            seq=seq,
            taken_at=room.updated_at or datetime(1970, 1, 1),
            state=room.model_dump(mode="json"),
        )

    # ── Journal (replay source) ──

    def journal(self, room_id: str | None = None) -> list[TwinEvent]:
        if room_id is None:
            return list(self._journal)
        return [e for e in self._journal if e.room_id == room_id]

    def export_journal(self) -> list[dict]:
        return [e.model_dump(mode="json") for e in self._journal]

    @staticmethod
    def import_journal(records: list[dict]) -> list[TwinEvent]:
        return [TwinEvent.model_validate(r) for r in records]

    def clear(self) -> None:
        self._rooms.clear()
        self._journal.clear()
        self._seq.clear()
