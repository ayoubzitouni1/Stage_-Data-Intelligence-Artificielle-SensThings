import uuid
from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


class TwinSnapshotDoc(Document):
    """A point-in-time digital-twin room state, persisted by the V3 worker.

    Mirrors services/analytics/digital_twin/models.TwinSnapshot. The journal
    events between snapshots are reconstructed from position_fixes +
    anomalies at replay time — snapshots are the fast-seek anchors.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str = ""
    room_id: str
    seq: int = 0
    taken_at: datetime
    state: dict = Field(default_factory=dict)  # Room.model_dump(mode="json")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "twin_snapshots"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("room_id", ASCENDING), ("taken_at", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("room_id", ASCENDING), ("seq", DESCENDING)]),
        ]
