"""Twin state models — pure Pydantic, JSON-serializable end to end.

Everything here must survive model_dump(mode="json") → the snapshot store,
the future API and the WebSocket all ship these dicts verbatim.
"""

from collections import deque
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.services.anomaly.events import Position, ZoneDef


class Candidate(BaseModel):
    """The person associated with a device during a session (optional)."""

    id: str
    name: str | None = None
    seat: str | None = None  # "col.row" grid label, matches IndividualAnalysis


class PathPoint(BaseModel):
    t: datetime
    x: float
    y: float
    speed_mps: float | None = None


class TwinDevice(BaseModel):
    device_id: str
    status: Literal["online", "offline", "unknown"] = "unknown"
    position: Position | None = None
    confidence: float | None = None
    error_m: float | None = None
    speed_mps: float | None = None
    heading_deg: float | None = None
    battery_pct: float | None = None
    risk_level: str | None = None
    risk_score: float | None = None
    candidate: Candidate | None = None
    last_seen: datetime | None = None
    path: list[PathPoint] = Field(default_factory=list)  # bounded by the twin


class Incident(BaseModel):
    """Anything the supervisor must see on the room view: an anomaly, a
    correlated incident, a zone breach."""

    id: str
    kind: Literal["anomaly", "correlated", "zone"] = "anomaly"
    rule_id: str | None = None
    device_ids: list[str] = Field(default_factory=list)
    severity: str = "medium"
    title: str = ""
    message: str = ""
    t: datetime
    position: Position | None = None


class Room(BaseModel):
    """Live state of one room (org_unit)."""

    id: str
    name: str = ""
    width_m: float = 20.0
    height_m: float = 12.0
    zones: list[ZoneDef] = Field(default_factory=list)
    devices: dict[str, TwinDevice] = Field(default_factory=dict)
    incidents: list[Incident] = Field(default_factory=list)  # most recent last, bounded
    updated_at: datetime | None = None


class TwinSnapshot(BaseModel):
    """Point-in-time serialization of one room."""

    room_id: str
    seq: int
    taken_at: datetime
    state: dict  # Room.model_dump(mode="json")


class TwinEvent(BaseModel):
    """One journaled mutation — the replay unit.

    kind → payload schema:
      position  → PositionEstimate dump
      telemetry → subset of TelemetryEvent (status/battery)
      anomaly   → Incident dump
      risk      → {device_id, level, score}
      candidate → {device_id, candidate}
    """

    t: datetime
    room_id: str
    kind: Literal["position", "telemetry", "anomaly", "risk", "candidate"]
    payload: dict
