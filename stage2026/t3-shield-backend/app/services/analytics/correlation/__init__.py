"""Event correlation (V3 Part 4) — anomalies are judged together, not alone.

Consumes streams of AnomalyEvent (from any repository — this package never
queries storage) and produces auditable CorrelatedIncidents of three kinds:

  sequence      — ordered per-device patterns (e.g. offline → zone exit → RF),
                  catalog in sequences.DEFAULT_PATTERNS
  collaborative — groups of devices whose anomalies repeatedly co-occur
                  within sync_jitter_s in the same org unit
  cascade       — severity escalation runs on one device

plus a CorrelationGraph (devices/rules, weighted co-occurrence edges) ready
for a frontend force-graph.

Pure stdlib + Pydantic; deterministic and idempotent under re-feeds.
Entry point: CorrelationEngine.feed(anomalies, now) → list[CorrelatedIncident].
"""

from app.services.analytics.correlation.cascade import CascadeDetector
from app.services.analytics.correlation.collaborative import CollaborativeDetector
from app.services.analytics.correlation.engine import CorrelationEngine
from app.services.analytics.correlation.graph import CorrelationGraph
from app.services.analytics.correlation.models import (
    CorrelatedIncident,
    CorrelationConfig,
    EvidenceRef,
    SequencePattern,
    SequenceStep,
)
from app.services.analytics.correlation.sequences import DEFAULT_PATTERNS, SequenceMatcher
from app.services.analytics.correlation.window import SlidingEventWindow

__all__ = [
    "CascadeDetector",
    "CollaborativeDetector",
    "CorrelatedIncident",
    "CorrelationConfig",
    "CorrelationEngine",
    "CorrelationGraph",
    "DEFAULT_PATTERNS",
    "EvidenceRef",
    "SequenceMatcher",
    "SequencePattern",
    "SequenceStep",
    "SlidingEventWindow",
]
