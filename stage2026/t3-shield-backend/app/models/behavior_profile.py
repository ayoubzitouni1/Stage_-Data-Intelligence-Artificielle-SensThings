from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import IndexModel, ASCENDING


class BehaviorProfileDoc(Document):
    """Persisted behavioural profile (analytics platform).

    Body mirrors services/analytics/profile.BehaviorProfile.as_dict() —
    Welford accumulators per feature, so the worker can restore profiles
    across restarts without replaying history. `id` = device_id (one profile
    per device).
    """

    id: str  # device_id
    client_id: str = ""
    n_events: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    stats: dict = Field(default_factory=dict)  # feature → {count, mean, m2}
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "behavior_profiles"
        indexes = [
            IndexModel([("client_id", ASCENDING)]),
        ]
