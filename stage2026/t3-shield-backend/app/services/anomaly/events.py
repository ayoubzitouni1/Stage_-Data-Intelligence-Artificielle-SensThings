"""Schemas for the anomaly engine — pure Pydantic, no Beanie.

TelemetryEvent is the engine's ONLY input format. Today it is built from
DeviceHeartbeat documents (see anomaly_bridge.heartbeat_to_event); when the
firmware starts sending richer data (continuous position, RSSI, IMU), extend
this schema and the rules pick it up — the storage layer doesn't change.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# Ordering helper for sorting / threshold comparisons.
SEVERITY_ORDER: dict[Severity, int] = {
    Severity.LOW: 0,
    Severity.MEDIUM: 1,
    Severity.HIGH: 2,
    Severity.CRITICAL: 3,
}


class Position(BaseModel):
    """Continuous position in the room plan, in meters (origin = room corner)."""

    x: float
    y: float


class TelemetryEvent(BaseModel):
    """One telemetry sample from a device.

    Superset of today's heartbeat payload plus the future positioning fields
    (position / rssi_dbm). Fields the firmware doesn't send yet stay None and
    the rules that need them simply skip evaluation.
    """

    device_id: str
    client_id: str = ""
    verificator_id: str = ""
    org_unit_id: str | None = None
    timestamp: datetime

    # ── Positioning (future data contract — None until firmware sends it) ──
    position: Position | None = None
    seat: str | None = None  # grid label "col.row" (matches IndividualAnalysis.position)
    rssi_dbm: float | None = None

    # ── Heartbeat-compatible fields ──
    device_status: str = "ok"
    app_status: str = "ok"
    sdr_status: str | None = None
    mobile_battery_level: int | None = None
    mobile: bool | None = None  # firmware-computed "is moving" flag
    actif: bool | None = None   # firmware-computed "is active" flag
    device_resources: dict | None = None  # cpu_load_1m, ram_percent, temperature_c, disk_percent


class AnomalyEvent(BaseModel):
    """One detected anomaly. Storage-agnostic — persisted by a repository."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str = ""
    device_id: str
    org_unit_id: str | None = None
    rule_id: str
    category: str  # connectivity | movement | zone | data_quality | behavior
    severity: Severity
    title: str
    message: str
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    event_timestamp: datetime | None = None  # timestamp of the triggering telemetry
    details: dict = Field(default_factory=dict)
    status: str = "open"  # open | acknowledged | resolved


class ZoneDef(BaseModel):
    """A polygon zone in room-plan coordinates (meters).

    kind="authorized": devices must stay inside the union of authorized zones.
    kind="forbidden":  entering triggers a critical anomaly.
    Zones with org_unit_id=None apply to every device; otherwise they only
    apply to events carrying the same org_unit_id.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    kind: Literal["authorized", "forbidden"]
    polygon: list[tuple[float, float]] = Field(min_length=3)
    org_unit_id: str | None = None
    classroom: str | None = None
