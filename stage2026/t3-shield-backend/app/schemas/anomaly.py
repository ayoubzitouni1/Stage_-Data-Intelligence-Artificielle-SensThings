"""API-facing schemas for the anomalies dashboard endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AnomalyOut(BaseModel):
    id: str
    client_id: str
    device_id: str
    org_unit_id: str | None = None
    rule_id: str
    category: str
    severity: str
    title: str
    message: str
    detected_at: datetime
    event_timestamp: datetime | None = None
    details: dict = Field(default_factory=dict)
    status: str


class AnomalyStatusUpdate(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]


class RuleCatalogEntry(BaseModel):
    rule_id: str
    category: str
    severity: str
    title: str
    description: str
