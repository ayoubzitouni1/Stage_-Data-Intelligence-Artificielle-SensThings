import uuid
from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


class PositionFix(Document):
    """One filtered position estimate, persisted by the V3 worker.

    Mirrors services/localization/models.PositionEstimate — the localization
    core stays storage-agnostic; the mapping lives in
    services/localization_bridge.py.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str = ""
    device_id: str
    org_unit_id: str | None = None
    x: float
    y: float
    confidence: float = 0.0
    error_m: float = 0.0
    accuracy_m: float = 0.0
    heading_deg: float | None = None
    speed_mps: float | None = None
    accel_mps2: float | None = None
    method: str = "fusion"       # fusion | fusion+kalman | dead_reckoning
    sources: list[str] = Field(default_factory=list)
    timestamp: datetime
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "position_fixes"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("device_id", ASCENDING), ("timestamp", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("org_unit_id", ASCENDING), ("timestamp", DESCENDING)]),
        ]
