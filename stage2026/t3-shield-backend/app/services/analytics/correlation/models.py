"""Data contracts of the correlation layer — pure Pydantic, no Beanie.

Design decisions:
  * CorrelatedIncident is storage-agnostic, exactly like AnomalyEvent: the
    engine produces it, a bridge/worker persists it. The correlation core
    never touches Mongo or Redis.
  * Every incident carries its EVIDENCE — the anomaly ids (with rule_id and
    timestamp) that justify it. This is an evidence product: a supervisor
    must be able to audit WHY an incident fired, anomaly by anomaly.
  * SequencePattern is declarative data, not code: ops can extend the
    catalog (sequences.DEFAULT_PATTERNS) without touching the matcher.
  * Scores are [0, 1], higher = more suspicious — same convention as every
    other anomaly-ish score in the platform (see backend_docs/v3-architecture.md).
"""

import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.services.anomaly.events import AnomalyEvent, Severity

IncidentKind = Literal["sequence", "collaborative", "cascade"]


def clamp01(x: float) -> float:
    """Clamp a score into [0, 1]."""
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def event_time(anomaly: AnomalyEvent) -> datetime:
    """Canonical timestamp of an anomaly for correlation purposes.

    Prefer the triggering telemetry timestamp (when the behaviour happened)
    over detected_at (when the engine noticed) — sweep-based rules can detect
    late, and correlation is about behavioural time, not detection time.
    """
    return anomaly.event_timestamp or anomaly.detected_at


class CorrelationConfig(BaseModel):
    """Tuning knobs of the correlation engine. Defaults are demo-sane."""

    # Sliding window: anomalies older than this are pruned and can no longer
    # participate in any correlation.
    window_s: float = 600.0

    # Collaborative detection: two anomalies "co-occur" when they fall within
    # sync_jitter_s of each other; a group is reported only after
    # min_sync_occurrences DISTINCT co-occurrence times (one coincidence is
    # not collaboration).
    sync_jitter_s: float = 30.0
    min_sync_occurrences: int = 2
    min_group_size: int = 2

    # Cascade detection: a run of anomalies with non-decreasing severity on
    # one device, each within cascade_max_gap_s of the previous, at least
    # cascade_min_events long, spanning at least cascade_min_categories
    # distinct rule categories and ending at cascade_min_final_severity+.
    cascade_max_gap_s: float = 300.0
    cascade_min_events: int = 3
    cascade_min_categories: int = 2
    cascade_min_final_severity: Severity = Severity.HIGH

    # Cap the evidence list persisted per incident (auditability vs payload).
    max_evidence: int = 20


class SequenceStep(BaseModel):
    """One step of a sequence pattern.

    The step matches any anomaly whose rule_id is in rule_ids. max_gap_s is
    the maximum delay allowed since the PREVIOUS matched step; it is ignored
    for the first step of a pattern.
    """

    rule_ids: set[str]
    max_gap_s: float = 300.0


class SequencePattern(BaseModel):
    """An ordered, auditable temporal pattern over one device's anomalies."""

    id: str
    name: str  # French, user-facing
    steps: list[SequenceStep] = Field(min_length=2)
    severity: Severity = Severity.HIGH
    base_score: float = 0.8  # score ceiling for this pattern, in [0, 1]

    def describe(self) -> dict:
        """Catalog entry (mirrors AnomalyRule.describe)."""
        return {
            "pattern_id": self.id,
            "name": self.name,
            "severity": self.severity.value,
            "base_score": self.base_score,
            "steps": [
                {"rule_ids": sorted(s.rule_ids), "max_gap_s": s.max_gap_s}
                for s in self.steps
            ],
        }


class EvidenceRef(BaseModel):
    """Pointer to one constituent anomaly of an incident."""

    anomaly_id: str
    device_id: str
    rule_id: str
    timestamp: datetime


class CorrelatedIncident(BaseModel):
    """One correlated incident. Storage-agnostic — persisted by a repository."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: IncidentKind
    pattern_id: str | None = None  # set for kind="sequence"
    client_id: str = ""
    org_unit_id: str | None = None
    device_ids: list[str]
    score: float  # [0, 1], higher = more suspicious
    severity: Severity
    title: str    # French, user-facing
    message: str  # French, user-facing
    evidence: list[EvidenceRef]
    window_start: datetime
    window_end: datetime
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict = Field(default_factory=dict)
