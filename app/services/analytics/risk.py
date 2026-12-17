"""Composite, explainable risk score (0-100) per device.

risk = min(100, rule_component + ml_component + profile_component)

  rule_component     — recent anomalies weighted by severity, with an
                       exponential time decay (half-life 10 min by default):
                       an anomaly from 30 min ago matters less than one from
                       30 s ago, and the score self-heals when a device
                       behaves again.
  ml_component       — best (max) normalized anomaly score across the
                       registered ML models, scaled to ml_weight.
  profile_component  — mean |z| of the top deviant features vs the device's
                       own behavioural profile, scaled to profile_weight.

Each component is reported separately (RiskBreakdown) — the dashboard shows
WHY a device is at 78, not just the number. Levels: normal < 30 ≤ elevated
< 60 ≤ high < 85 ≤ critical.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel

from app.services.anomaly.events import AnomalyEvent, Severity

SEVERITY_WEIGHTS: dict[Severity, float] = {
    Severity.LOW: 6.0,
    Severity.MEDIUM: 14.0,
    Severity.HIGH: 28.0,
    Severity.CRITICAL: 45.0,
}

LEVELS = [(85.0, "critical"), (60.0, "high"), (30.0, "elevated"), (0.0, "normal")]


def risk_level(score: float) -> str:
    for threshold, name in LEVELS:
        if score >= threshold:
            return name
    return "normal"


class RiskBreakdown(BaseModel):
    device_id: str
    at: datetime
    risk: float
    level: str
    rule_component: float
    ml_component: float
    profile_component: float
    active_anomalies: list[dict] = []   # rule_id, severity, age_s, decayed_weight
    top_deviations: list[dict] = []     # from BehaviorProfile.deviations()
    ml_scores: dict = {}                # model_name → normalized score


@dataclass
class _DeviceRiskState:
    anomalies: list = field(default_factory=list)  # (AnomalyEvent, detected_at)
    last_ml_scores: dict = field(default_factory=dict)
    last_deviations: list = field(default_factory=list)
    last_breakdown: RiskBreakdown | None = None


class RiskScorer:
    def __init__(
        self,
        half_life_s: float = 600.0,
        ml_weight: float = 30.0,
        profile_weight: float = 20.0,
        max_anomaly_age_s: float = 3600.0,
        top_k_deviations: int = 3,
    ):
        self.half_life_s = half_life_s
        self.ml_weight = ml_weight
        self.profile_weight = profile_weight
        self.max_anomaly_age_s = max_anomaly_age_s
        self.top_k = top_k_deviations
        self._devices: dict[str, _DeviceRiskState] = {}

    def _st(self, device_id: str) -> _DeviceRiskState:
        st = self._devices.get(device_id)
        if st is None:
            st = _DeviceRiskState()
            self._devices[device_id] = st
        return st

    # ── Feeders (called by the pipeline) ──

    def add_anomalies(self, anomalies: list[AnomalyEvent]) -> None:
        for a in anomalies:
            self._st(a.device_id).anomalies.append(a)

    def set_ml_scores(self, device_id: str, scores: dict[str, float]) -> None:
        """scores: model_name → normalized anomaly score in [0, 1]."""
        self._st(device_id).last_ml_scores = dict(scores)

    def set_deviations(self, device_id: str, deviations: list[dict]) -> None:
        self._st(device_id).last_deviations = list(deviations)

    # ── Scoring ──

    def compute(self, device_id: str, now: datetime) -> RiskBreakdown:
        st = self._st(device_id)

        # Anomaly components with exponential decay. ML detections (rule_id
        # prefix "ML_", set by MLDetectorRule) are attributed to the ML
        # component — NOT to the deterministic rule component — so a device
        # flagged only by a model never shows phantom "rule" risk, and the ML
        # signal is never double-counted (anomaly + continuous score).
        active = []
        rule_score = 0.0
        ml_anomaly_score = 0.0
        kept = []
        for a in st.anomalies:
            age = (now - a.detected_at).total_seconds()
            if age < 0:
                age = 0.0
            if age > self.max_anomaly_age_s:
                continue  # fully expired — drop from state
            kept.append(a)
            decayed = SEVERITY_WEIGHTS[a.severity] * math.pow(0.5, age / self.half_life_s)
            if a.rule_id.startswith("ML_"):
                ml_anomaly_score += decayed
            else:
                rule_score += decayed
            active.append({
                "rule_id": a.rule_id,
                "severity": a.severity.value,
                "age_s": round(age, 1),
                "decayed_weight": round(decayed, 2),
            })
        st.anomalies = kept

        # ML component: worst signal wins (max, not mean — one confident
        # detector should not be diluted by abstaining ones), capped at
        # ml_weight so ML can never dominate the deterministic tier.
        ml_continuous = 0.0
        if st.last_ml_scores:
            ml_continuous = max(0.0, min(1.0, max(st.last_ml_scores.values()))) * self.ml_weight
        ml_score = min(self.ml_weight, max(ml_continuous, ml_anomaly_score))

        # Profile component: mean |z| of the top-k deviations, saturating at z=6.
        profile_score = 0.0
        if st.last_deviations:
            top = st.last_deviations[: self.top_k]
            mean_z = sum(min(abs(d["z"]), 6.0) for d in top) / len(top)
            profile_score = (mean_z / 6.0) * self.profile_weight

        risk = min(100.0, rule_score + ml_score + profile_score)
        breakdown = RiskBreakdown(
            device_id=device_id,
            at=now,
            risk=round(risk, 1),
            level=risk_level(risk),
            rule_component=round(min(rule_score, 100.0), 1),
            ml_component=round(ml_score, 1),
            profile_component=round(profile_score, 1),
            active_anomalies=sorted(active, key=lambda x: -x["decayed_weight"])[:10],
            top_deviations=st.last_deviations[: self.top_k],
            ml_scores={k: round(v, 3) for k, v in st.last_ml_scores.items()},
        )
        st.last_breakdown = breakdown
        return breakdown

    def last(self, device_id: str) -> RiskBreakdown | None:
        st = self._devices.get(device_id)
        return st.last_breakdown if st else None

    def device_ids(self) -> list[str]:
        return list(self._devices.keys())

    def remove(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def clear(self) -> None:
        self._devices.clear()
