"""Cross-device synchronisation detection within an org unit.

Design decisions:
  * Co-occurrence is bucketed, not pairwise-scanned: anomalies of one org
    unit are greedily clustered into time buckets of span ≤ sync_jitter_s.
    A bucket with ≥ min_group_size distinct devices is one "co-occurrence
    time". One coincidence proves nothing — a group is reported only after
    min_sync_occurrences DISTINCT co-occurrence times.
  * Groups are connected components of the pair graph (pairs that co-occur
    often enough), so A~B and B~C merge into one {A,B,C} incident instead of
    two pair incidents.
  * Synchronisation score = 0.45·occurrences + 0.25·group size + 0.30·tightness
    (each term normalised) — more repeats, more devices and tighter alignment
    all raise suspicion.
  * Dedup by (org_unit, device set): the same group is reported once per
    engine lifetime; re-feeding the same anomalies is a no-op.
"""

from datetime import datetime

from app.services.anomaly.events import AnomalyEvent, Severity

from app.services.analytics.correlation.models import (
    CorrelatedIncident,
    CorrelationConfig,
    EvidenceRef,
    clamp01,
    event_time,
)


class _Bucket:
    """One greedy time cluster of anomalies (span ≤ sync_jitter_s)."""

    def __init__(self) -> None:
        self.events: list[AnomalyEvent] = []

    @property
    def devices(self) -> set[str]:
        return {a.device_id for a in self.events}

    @property
    def start(self) -> datetime:
        return event_time(self.events[0])

    @property
    def span_s(self) -> float:
        return (event_time(self.events[-1]) - event_time(self.events[0])).total_seconds()


class CollaborativeDetector:
    """Finds groups of devices whose anomalies repeatedly co-occur in time."""

    def __init__(self, config: CorrelationConfig):
        self.config = config
        # ("collaborative", org_unit_id, frozenset(device_ids)) already emitted
        self._emitted: set[tuple[str, str | None, frozenset[str]]] = set()

    # ── Clustering ──

    def _buckets(self, events: list[AnomalyEvent]) -> list[_Bucket]:
        """Greedy time clustering; events must be time-ordered."""
        buckets: list[_Bucket] = []
        current: _Bucket | None = None
        for a in events:
            if current is None or (event_time(a) - current.start).total_seconds() > self.config.sync_jitter_s:
                current = _Bucket()
                buckets.append(current)
            current.events.append(a)
        return buckets

    @staticmethod
    def _components(pairs: set[tuple[str, str]]) -> list[set[str]]:
        """Connected components of the qualified pair graph."""
        adjacency: dict[str, set[str]] = {}
        for a, b in pairs:
            adjacency.setdefault(a, set()).add(b)
            adjacency.setdefault(b, set()).add(a)
        seen: set[str] = set()
        components: list[set[str]] = []
        for node in sorted(adjacency):
            if node in seen:
                continue
            component: set[str] = set()
            stack = [node]
            while stack:
                cur = stack.pop()
                if cur in component:
                    continue
                component.add(cur)
                stack.extend(adjacency[cur] - component)
            seen |= component
            components.append(component)
        return components

    # ── Public API ──

    def detect(
        self,
        events_by_org: dict[str | None, list[AnomalyEvent]],
        now: datetime,
    ) -> tuple[list[CorrelatedIncident], dict[tuple[str, str], int]]:
        """Returns (incidents, pair co-occurrence counts for the graph)."""
        cfg = self.config
        incidents: list[CorrelatedIncident] = []
        all_pair_counts: dict[tuple[str, str], int] = {}

        for org_unit_id in sorted(events_by_org, key=lambda k: (k is None, k or "")):
            events = events_by_org[org_unit_id]
            multi = [b for b in self._buckets(events) if len(b.devices) >= 2]
            if not multi:
                continue

            # Count co-occurrences per unordered device pair.
            pair_counts: dict[tuple[str, str], int] = {}
            for bucket in multi:
                devs = sorted(bucket.devices)
                for i in range(len(devs)):
                    for j in range(i + 1, len(devs)):
                        pair = (devs[i], devs[j])
                        pair_counts[pair] = pair_counts.get(pair, 0) + 1
            for pair, count in pair_counts.items():
                all_pair_counts[pair] = max(all_pair_counts.get(pair, 0), count)

            qualified = {p for p, c in pair_counts.items() if c >= cfg.min_sync_occurrences}
            for group in self._components(qualified):
                if len(group) < cfg.min_group_size:
                    continue
                key = ("collaborative", org_unit_id, frozenset(group))
                if key in self._emitted:
                    continue

                group_buckets = [b for b in multi if len(b.devices & group) >= 2]
                occurrences = len(group_buckets)
                if occurrences < cfg.min_sync_occurrences:
                    continue

                mean_span = sum(b.span_s for b in group_buckets) / occurrences
                tightness = clamp01(1.0 - mean_span / cfg.sync_jitter_s) if cfg.sync_jitter_s > 0 else 1.0
                occ_norm = clamp01(occurrences / max(1.0, cfg.min_sync_occurrences * 2.0))
                size_norm = clamp01(len(group) / 5.0)
                score = clamp01(0.45 * occ_norm + 0.25 * size_norm + 0.30 * tightness)
                severity = (
                    Severity.CRITICAL
                    if len(group) >= 3 and occurrences >= cfg.min_sync_occurrences * 2
                    else Severity.HIGH
                )

                evidence_events = sorted(
                    (a for b in group_buckets for a in b.events if a.device_id in group),
                    key=lambda a: (event_time(a), a.id),
                )
                devices = sorted(group)
                first = evidence_events[0]
                incidents.append(CorrelatedIncident(
                    kind="collaborative",
                    pattern_id=None,
                    client_id=first.client_id,
                    org_unit_id=org_unit_id,
                    device_ids=devices,
                    score=round(score, 3),
                    severity=severity,
                    title="Fraude collaborative",
                    message=(
                        f"Comportements synchronisés détectés entre {len(devices)} appareils "
                        f"({', '.join(devices)}) : {occurrences} co-occurrences d'anomalies "
                        f"à moins de {cfg.sync_jitter_s:.0f} s d'écart."
                    ),
                    evidence=[
                        EvidenceRef(
                            anomaly_id=a.id,
                            device_id=a.device_id,
                            rule_id=a.rule_id,
                            timestamp=event_time(a),
                        )
                        for a in evidence_events[: cfg.max_evidence]
                    ],
                    window_start=event_time(evidence_events[0]),
                    window_end=event_time(evidence_events[-1]),
                    detected_at=now,
                    details={
                        "occurrences": occurrences,
                        "occurrence_times": [b.start.isoformat() for b in group_buckets],
                        "mean_span_s": round(mean_span, 1),
                        "tightness": round(tightness, 3),
                        "sync_jitter_s": cfg.sync_jitter_s,
                    },
                ))
                self._emitted.add(key)

        return incidents, all_pair_counts
