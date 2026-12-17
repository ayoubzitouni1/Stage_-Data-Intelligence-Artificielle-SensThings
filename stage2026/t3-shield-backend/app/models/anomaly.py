import uuid
from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import IndexModel, ASCENDING, DESCENDING


class Anomaly(Document):
    """A detected anomaly, persisted by the anomaly engine worker.

    Mirrors services/anomaly/events.AnomalyEvent — the engine core stays
    storage-agnostic; the mapping lives in services/anomaly_bridge.py.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str = ""
    device_id: str
    org_unit_id: str | None = None
    rule_id: str
    category: str  # connectivity | movement | zone | data_quality | behavior
    severity: str  # low | medium | high | critical
    title: str
    message: str
    detected_at: datetime
    event_timestamp: datetime | None = None
    details: dict = Field(default_factory=dict)
    status: str = "open"  # open | acknowledged | resolved
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "anomalies"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("detected_at", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("device_id", ASCENDING), ("detected_at", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("status", ASCENDING), ("severity", ASCENDING)]),
        ]
