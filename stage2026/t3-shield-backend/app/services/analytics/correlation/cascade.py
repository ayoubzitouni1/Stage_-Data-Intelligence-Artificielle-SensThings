"""Cascade (escalation) detection on one device's anomaly stream.

Design decisions:
  * A cascade is a run of anomalies with NON-DECREASING severity, each within
    cascade_max_gap_s of the previous, that actually escalates (last severity
    strictly above the first), spans ≥ cascade_min_categories distinct rule
    categories and ends at cascade_min_final_severity or above. Requiring
    category diversity separates a genuine multi-front escalation from one
    rule re-firing.
  * Greedy chain building (restart on any severity drop or gap break) — the
    heuristic is simple enough to explain to a supervisor, which matters more
    here than catching every exotic interleaving.
  * Dedup by the first evidence anomaly id: a chain that merely grows by one
    event is the SAME escalation and is not re-reported.
"""

from datetime import datetime

from app.services.anomaly.events import AnomalyEvent, SEVERITY_ORDER

from app.services.analytics.correlation.models import (
    CorrelatedIncident,
    CorrelationConfig,
    EvidenceRef,
    clamp01,
    event_time,
)


class CascadeDetector:
    """Detects severity escalations (low → … → critical) per device."""

    def __init__(self, config: CorrelationConfig):
        self.config = config
        # ("cascade", device_id, first_evidence_anomaly_id) already emitted
        self._emitted: set[tuple[str, str, str]] = set()

    # ── Chain building ──

    def _chains(self, events: list[AnomalyEvent]) -> list[list[AnomalyEvent]]:
        """Maximal non-decreasing severity runs; events must be time-ordered."""
        chains: list[list[AnomalyEvent]] = []
        current: list[AnomalyEvent] = []
        for a in events:
            if current:
                prev = current[-1]
                gap = (event_time(a) - event_time(prev)).total_seconds()
                if gap <= self.config.cascade_max_gap_s and (
                    SEVERITY_ORDER[a.severity] >= SEVERITY_ORDER[prev.severity]
                ):
                    current.append(a)
                    continue
                chains.append(current)
            current = [a]
        if current:
            chains.append(current)
        return chains

    def _qualifies(self, chain: list[AnomalyEvent]) -> bool:
        cfg = self.config
        if len(chain) < cfg.cascade_min_events:
            return False
        first, last = chain[0], chain[-1]
        if SEVERITY_ORDER[last.severity] < SEVERITY_ORDER[cfg.cascade_min_final_severity]:
            return False
        if SEVERITY_ORDER[last.severity] <= SEVERITY_ORDER[first.severity]:
            return False  # no actual escalation
        return len({a.category for a in chain}) >= cfg.cascade_min_categories

    @staticmethod
    def _score(chain: list[AnomalyEvent], max_gap_s: float) -> tuple[float, float]:
        """Returns (score, tightness): bigger jump, longer chain, faster = higher."""
        escalation = (
            SEVERITY_ORDER[chain[-1].severity] - SEVERITY_ORDER[chain[0].severity]
        ) / 3.0
        length_norm = clamp01(len(chain) / 5.0)
        elapsed = (event_time(chain[-1]) - event_time(chain[0])).total_seconds()
        max_elapsed = max_gap_s * (len(chain) - 1)
        tightness = 1.0 if max_elapsed <= 0 else clamp01(1.0 - elapsed / max_elapsed)
        score = clamp01(0.35 + 0.25 * escalation + 0.20 * length_norm + 0.20 * tightness)
        return score, tightness

    # ── Public API ──

    def detect_device(
        self, device_id: str, events: list[AnomalyEvent], now: datetime
    ) -> list[CorrelatedIncident]:
        incidents: list[CorrelatedIncident] = []
        for chain in self._chains(events):
            if not self._qualifies(chain):
                continue
            key = ("cascade", device_id, chain[0].id)
            if key in self._emitted:
                continue
            score, tightness = self._score(chain, self.config.cascade_max_gap_s)
            elapsed = (event_time(chain[-1]) - event_time(chain[0])).total_seconds()
            first, last = chain[0], chain[-1]
            incidents.append(CorrelatedIncident(
                kind="cascade",
                pattern_id=None,
                client_id=first.client_id,
                org_unit_id=first.org_unit_id,
                device_ids=[device_id],
                score=round(score, 3),
                severity=last.severity,
                title="Escalade d'anomalies",
                message=(
                    f"Escalade détectée sur l'appareil {device_id} : {len(chain)} anomalies "
                    f"de sévérité croissante ({first.severity.value} → {last.severity.value}) "
                    f"en {elapsed:.0f} s."
                ),
                evidence=[
                    EvidenceRef(
                        anomaly_id=a.id,
                        device_id=a.device_id,
                        rule_id=a.rule_id,
                        timestamp=event_time(a),
                    )
                    for a in chain[: self.config.max_evidence]
                ],
                window_start=event_time(first),
                window_end=event_time(last),
                detected_at=now,
                details={
                    "elapsed_s": round(elapsed, 1),
                    "tightness": round(tightness, 3),
                    "severities": [a.severity.value for a in chain],
                    "categories": sorted({a.category for a in chain}),
                },
            ))
            self._emitted.add(key)
        return incidents
