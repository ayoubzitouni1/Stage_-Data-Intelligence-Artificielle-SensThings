from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import IndexModel, ASCENDING, DESCENDING


class DeviceRisk(Document):
    """Latest risk snapshot per device (analytics platform).

    One doc per device (id = device_id), upserted by the anomaly-engine
    worker every run — the dashboard API reads these instead of reaching into
    the worker's memory. Mirrors services/analytics/risk.RiskBreakdown.
    """

    id: str  # device_id
    client_id: str = ""
    org_unit_id: str | None = None
    risk: float = 0.0
    level: str = "normal"  # normal | elevated | high | critical
    rule_component: float = 0.0
    ml_component: float = 0.0
    profile_component: float = 0.0
    active_anomalies: list[dict] = Field(default_factory=list)
    top_deviations: list[dict] = Field(default_factory=list)
    ml_scores: dict = Field(default_factory=dict)
    computed_at: datetime | None = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "device_risk"
        indexes = [
            IndexModel([("client_id", ASCENDING), ("risk", DESCENDING)]),
            IndexModel([("client_id", ASCENDING), ("level", ASCENDING)]),
        ]
