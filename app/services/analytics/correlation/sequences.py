"""Temporal sequence matching over one device's anomaly window.

Design decisions:
  * Patterns are declarative (SequencePattern) and the catalog lives HERE, in
    DEFAULT_PATTERNS — the single obvious place ops extend. The matcher never
    hardcodes a rule_id.
  * Matching is exhaustive with backtracking over anchors (window sizes are
    tiny), returning the EARLIEST match — deterministic regardless of arrival
    order, since the window sorts events.
  * Dedup: at most one incident per (device, pattern) per window — after an
    emit, any match whose first step starts at or before the emitted match's
    last step is suppressed. Re-feeding the same anomalies is therefore a
    no-op; a genuinely new occurrence (all steps later) fires again.
  * Score = base_score × (0.55 + 0.30·tightness + 0.15·severity_factor):
    a faster sequence and graver constituents score higher, capped at the
    pattern's base_score. Monotonic in tightness by construction.
"""

from datetime import datetime

from app.services.anomaly.events import AnomalyEvent, SEVERITY_ORDER, Severity

from app.services.analytics.correlation.models import (
    CorrelatedIncident,
    CorrelationConfig,
    EvidenceRef,
    SequencePattern,
    SequenceStep,
    clamp01,
    event_time,
)

# ── Pattern catalog ──────────────────────────────────────────────────────────
# Extend HERE. rule_ids must exist in app/services/anomaly/rules (see
# build_default_rules); severity/base_score express operational gravity.

DEFAULT_PATTERNS: list[SequencePattern] = [
    SequencePattern(
        id="SEQ_FRAUDE_PROBABLE",
        name="Fraude probable",
        steps=[
            # 1. The device goes dark (connectivity loss of any kind)…
            SequenceStep(rule_ids={"DEVICE_OFFLINE", "SIGNAL_LOSS", "MISSING_DATA"}),
            # 2. …then leaves its authorized zone or enters a forbidden one…
            SequenceStep(rule_ids={"ZONE_EXIT", "FORBIDDEN_ZONE"}, max_gap_s=300.0),
            # 3. …then an RF or behavioural anomaly confirms suspicious activity.
            SequenceStep(rule_ids={"SIGNAL_LOSS", "UNUSUAL_BEHAVIOR"}, max_gap_s=300.0),
        ],
        severity=Severity.CRITICAL,
        base_score=0.9,
    ),
    SequencePattern(
        id="SEQ_EVASION",
        name="Tentative d'évasion",
        steps=[
            # Zone breach immediately followed by abnormal speed = flight.
            SequenceStep(rule_ids={"ZONE_EXIT", "FORBIDDEN_ZONE"}),
            SequenceStep(rule_ids={"ABNORMAL_SPEED"}, max_gap_s=120.0),
        ],
        severity=Severity.HIGH,
        base_score=0.8,
    ),
    SequencePattern(
        id="SEQ_MASQUAGE",
        name="Masquage suspect",
        steps=[
            # Data-quality degradation followed by silence/immobility suggests
            # deliberate tampering to hide activity.
            SequenceStep(rule_ids={"SENSOR_FAULT", "DATA_INCONSISTENCY"}),
            SequenceStep(
                rule_ids={"ABNORMAL_IMMOBILITY", "DEVICE_OFFLINE", "MISSING_DATA"},
                max_gap_s=300.0,
            ),
        ],
        severity=Severity.HIGH,
        base_score=0.7,
    ),
]


class SequenceMatcher:
    """Matches SequencePatterns against a single device's ordered window."""

    def __init__(self, config: CorrelationConfig, patterns: list[SequencePattern] | None = None):
        self.config = config
        self.patterns: list[SequencePattern] = list(patterns) if patterns is not None else list(DEFAULT_PATTERNS)
        # (device_id, pattern_id) → event time of the last step of the last emit
        self._last_emitted_end: dict[tuple[str, str], datetime] = {}

    # ── Matching core ──

    @staticmethod
    def _find_match(events: list[AnomalyEvent], pattern: SequencePattern) -> list[AnomalyEvent] | None:
        """Earliest ordered match of the pattern, or None.

        events must be time-ordered. Each step must use a distinct anomaly,
        strictly after the previous step's anomaly in the ordering, within
        that step's max_gap_s of the previous matched timestamp.
        """
        steps = pattern.steps

        def dfs(step_idx: int, start_idx: int, prev_time: datetime | None) -> list[AnomalyEvent] | None:
            if step_idx == len(steps):
                return []
            step = steps[step_idx]
            for i in range(start_idx, len(events)):
                e = events[i]
                t = event_time(e)
                if prev_time is not None and (t - prev_time).total_seconds() > step.max_gap_s:
                    break  # events are sorted: later candidates only get worse
                if e.rule_id in step.rule_ids:
                    rest = dfs(step_idx + 1, i + 1, t)
                    if rest is not None:
                        return [e, *rest]
            return None

        return dfs(0, 0, None)

    @staticmethod
    def _score(pattern: SequencePattern, matched: list[AnomalyEvent]) -> tuple[float, float]:
        """Returns (score, tightness). Faster + graver = higher."""
        max_total = sum(s.max_gap_s for s in pattern.steps[1:])
        elapsed = (event_time(matched[-1]) - event_time(matched[0])).total_seconds()
        tightness = 1.0 if max_total <= 0 else clamp01(1.0 - elapsed / max_total)
        sev_factor = max(SEVERITY_ORDER[a.severity] for a in matched) / 3.0
        score = clamp01(pattern.base_score * (0.55 + 0.30 * tightness + 0.15 * sev_factor))
        return score, tightness

    # ── Public API ──

    def match_device(
        self, device_id: str, events: list[AnomalyEvent], now: datetime
    ) -> list[CorrelatedIncident]:
        """At most one incident per pattern for this device's current window."""
        incidents: list[CorrelatedIncident] = []
        for pattern in self.patterns:
            matched = self._find_match(events, pattern)
            if matched is None:
                continue
            key = (device_id, pattern.id)
            last_end = self._last_emitted_end.get(key)
            if last_end is not None and event_time(matched[0]) <= last_end:
                continue  # overlaps an already-reported occurrence
            score, tightness = self._score(pattern, matched)
            elapsed = (event_time(matched[-1]) - event_time(matched[0])).total_seconds()
            first = matched[0]
            incidents.append(CorrelatedIncident(
                kind="sequence",
                pattern_id=pattern.id,
                client_id=first.client_id,
                org_unit_id=first.org_unit_id,
                device_ids=[device_id],
                score=round(score, 3),
                severity=pattern.severity,
                title=pattern.name,
                message=(
                    f"Séquence « {pattern.name} » détectée sur l'appareil {device_id} : "
                    f"{len(matched)} anomalies enchaînées en {elapsed:.0f} s "
                    f"({' → '.join(a.rule_id for a in matched)})."
                ),
                evidence=[
                    EvidenceRef(
                        anomaly_id=a.id,
                        device_id=a.device_id,
                        rule_id=a.rule_id,
                        timestamp=event_time(a),
                    )
                    for a in matched[: self.config.max_evidence]
                ],
                window_start=event_time(matched[0]),
                window_end=event_time(matched[-1]),
                detected_at=now,
                details={
                    "elapsed_s": round(elapsed, 1),
                    "tightness": round(tightness, 3),
                    "matched_rule_ids": [a.rule_id for a in matched],
                },
            ))
            self._last_emitted_end[key] = event_time(matched[-1])
        return incidents
