import uuid
from datetime import datetime, timezone
from typing import Literal

from beanie import Document
from pydantic import Field
from pymongo import IndexModel, ASCENDING


class Zone(Document):
    """A polygon zone (room-plan coordinates, meters) used by the anomaly
    engine's zone rules (ZONE_EXIT / FORBIDDEN_ZONE).

    org_unit_id=None → zone applies to every device of the client;
    otherwise only to devices whose telemetry carries that org_unit_id.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str
    org_unit_id: str | None = None
    classroom: str | None = None
    name: str = Field(max_length=200)
    kind: Literal["authorized", "forbidden"]
    # Polygon vertices [[x, y], ...] in meters — min 3 points.
    polygon: list[list[float]] = Field(min_length=3)
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "zones"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("is_active", ASCENDING)]),
            IndexModel([("client_id", ASCENDING), ("org_unit_id", ASCENDING)]),
        ]
