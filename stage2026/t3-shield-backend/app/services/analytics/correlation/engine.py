"""CorrelationEngine — the facade the V3 worker talks to.

Design decisions:
  * Pure compute, same contract as AnalyticsPipeline: feed(anomalies, now)
    returns incidents; the CALLER persists/publishes them. No Beanie, Redis,
    FastAPI or app.config anywhere in this package.
  * Deterministic and idempotent: the window rejects duplicate anomaly ids,
    every detector deduplicates its emissions, devices are processed in
    sorted order — feeding the same batch twice returns [] the second time.
  * The graph is fed only from window-accepted (new) anomalies and max-merged
    pair counts, so its weights are stable under re-feeds too.
  * describe_patterns() mirrors AnomalyRule.describe(): the API/demo can show
    the sequence catalog without importing matcher internals.
"""

from datetime import datetime

from app.services.anomaly.events import AnomalyEvent

from app.services.analytics.correlation.cascade import CascadeDetector
from app.services.analytics.correlation.collaborative import CollaborativeDetector
from app.services.analytics.correlation.graph import CorrelationGraph
from app.services.analytics.correlation.models import (
    CorrelatedIncident,
    CorrelationConfig,
    SequencePattern,
)
from app.services.analytics.correlation.sequences import SequenceMatcher
from app.services.analytics.correlation.window import SlidingEventWindow


class CorrelationEngine:
    """Correlates AnomalyEvents into sequence / collaborative / cascade incidents."""

    def __init__(
        self,
        config: CorrelationConfig | None = None,
        patterns: list[SequencePattern] | None = None,
    ):
        self.config = config or CorrelationConfig()
        self._window = SlidingEventWindow(self.config.window_s)
        self._sequences = SequenceMatcher(self.config, patterns)
        self._collaborative = CollaborativeDetector(self.config)
        self._cascades = CascadeDetector(self.config)
        self._graph = CorrelationGraph()

    # ── Main entry point ──

    def feed(self, anomalies: list[AnomalyEvent], now: datetime) -> list[CorrelatedIncident]:
        """Ingest a batch of anomalies and return the NEW incidents they cause."""
        accepted = [a for a in anomalies if self._window.add(a)]
        self._window.prune(now)

        for a in accepted:
            self._graph.add_anomaly(a.device_id, a.rule_id)

        incidents: list[CorrelatedIncident] = []

        # Per-device detectors — only devices touched by this batch can
        # produce new evidence, so only they are re-examined.
        for device_id in sorted({a.device_id for a in accepted}):
            events = self._window.device_events(device_id)
            incidents.extend(self._sequences.match_device(device_id, events, now))
            incidents.extend(self._cascades.detect_device(device_id, events, now))

        # Cross-device detector — runs on the whole window (a new anomaly on
        # device A can complete a group involving B and C).
        collaborative, pair_counts = self._collaborative.detect(
            self._window.events_by_org_unit(), now
        )
        incidents.extend(collaborative)
        for (device_a, device_b), count in pair_counts.items():
            self._graph.record_pair(device_a, device_b, count)

        return incidents

    # ── Introspection ──

    def graph(self) -> CorrelationGraph:
        return self._graph

    def describe_patterns(self) -> list[dict]:
        """Catalog of the active sequence patterns (API /correlation/patterns)."""
        return [p.describe() for p in self._sequences.patterns]

    def window_size(self) -> int:
        return len(self._window)
