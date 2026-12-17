import uuid
from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


class CorrelatedIncidentDoc(Document):
    """A correlated incident (sequence / collaborative / cascade), persisted
    by the V3 worker. Mirrors services/analytics/correlation/models.
    CorrelatedIncident."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_id: str = ""
    org_unit_id: str | None = None
    kind: str  # sequence | collaborative | cascade
    pattern_id: str | None = None
    device_ids: list[str] = Field(default_factory=list)
    score: float = 0.0
    severity: str = "medium"
    title: str = ""
    message: str = ""
    evidence: list[dict] = Field(default_factory=list)  # anomaly refs (id, rule_id, t)
    window_start: datetime | None = None
    window_end: datetime | None = None
    detected_at: datetime
    status: str = "open"  # open | acknowledged | resolved
    details: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "correlated_incidents"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("detected_at", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("kind", ASCENDING), ("detected_at", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("device_ids", ASCENDING), ("detected_at", DESCENDING)]),
        ]
