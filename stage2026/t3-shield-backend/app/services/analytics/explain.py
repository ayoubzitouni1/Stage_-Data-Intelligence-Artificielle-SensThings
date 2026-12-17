"""Explainability layer — WHY was this anomaly raised?

Two complementary explanation sources, merged into one Explanation object:

  1. Rule evidence — deterministic: the rule's own details (threshold vs
     observed value). Rules are self-explanatory by construction; we render
     their details into ranked, human-readable factors.
  2. Behavioural evidence — model-agnostic: which features of the triggering
     FeatureVector deviate from the device's OWN profile (z-scores). This is
     the same attribution used for ML detectors: no SHAP dependency, honest
     "feature deviation" attribution that works for IForest/LOF/OC-SVM/AE
     alike (they share the FeatureVector input).

Every factor carries a weight in [0,1] so the UI can size/sort them.
"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.services.analytics.features import FeatureVector
from app.services.analytics.profile import BehaviorProfile
from app.services.anomaly.events import AnomalyEvent

# Human labels for feature names (UI rendering).
FEATURE_LABELS: dict[str, str] = {
    "speed_mps": "vitesse (m/s)",
    "accel_mps2": "accélération (m/s²)",
    "turn_deg": "virage (°)",
    "gap_s": "intervalle entre télémétries (s)",
    "distance_m": "déplacement (m)",
    "stillness_s": "temps sans mouvement (s)",
    "battery_pct": "batterie (%)",
    "battery_delta": "variation batterie (%)",
    "temperature_c": "température (°C)",
    "cpu_load": "charge CPU",
}


class ExplanationFactor(BaseModel):
    source: str  # rule | profile | ml
    factor: str
    detail: str
    weight: float = Field(ge=0.0, le=1.0)


class Explanation(BaseModel):
    anomaly_id: str
    rule_id: str
    device_id: str
    at: datetime
    summary: str
    factors: list[ExplanationFactor] = []
    feature_snapshot: dict = {}


class Explainer:
    def __init__(self, min_abs_z: float = 2.0, max_factors: int = 6):
        self.min_abs_z = min_abs_z
        self.max_factors = max_factors

    def explain(
        self,
        anomaly: AnomalyEvent,
        fv: FeatureVector | None = None,
        profile: BehaviorProfile | None = None,
    ) -> Explanation:
        factors: list[ExplanationFactor] = []

        # 1 — Rule evidence: the rule's message IS the primary explanation;
        # its details dict provides the observed-vs-threshold specifics.
        factors.append(ExplanationFactor(
            source="rule",
            factor=f"Règle {anomaly.rule_id}",
            detail=anomaly.message,
            weight=1.0,
        ))
        for key, value in (anomaly.details or {}).items():
            if isinstance(value, (int, float, str)):
                factors.append(ExplanationFactor(
                    source="rule",
                    factor=key,
                    detail=f"{key} = {value}",
                    weight=0.7,
                ))

        # 2 — Behavioural evidence: deviations vs the device's own profile.
        deviation_texts: list[str] = []
        if fv is not None and profile is not None and profile.is_mature():
            for d in profile.deviations(fv, min_abs_z=self.min_abs_z):
                label = FEATURE_LABELS.get(d["feature"], d["feature"])
                direction = "au-dessus" if d["z"] > 0 else "en dessous"
                text = (
                    f"{label}: {d['value']} — habitude de cet appareil "
                    f"{d['baseline_mean']} ± {d['baseline_std']} (|z|={abs(d['z'])})"
                )
                deviation_texts.append(f"{label} {direction} de l'habitude (z={d['z']})")
                factors.append(ExplanationFactor(
                    source="profile",
                    factor=label,
                    detail=text,
                    # z=2 → 0.33, z≥6 → 1.0
                    weight=min(abs(d["z"]), 6.0) / 6.0,
                ))

        factors.sort(key=lambda f: -f.weight)
        factors = factors[: self.max_factors]

        summary = anomaly.message
        if deviation_texts:
            summary += " · " + " ; ".join(deviation_texts[:2])

        return Explanation(
            anomaly_id=anomaly.id,
            rule_id=anomaly.rule_id,
            device_id=anomaly.device_id,
            at=anomaly.detected_at,
            summary=summary,
            factors=factors,
            feature_snapshot=fv.as_dict() if fv is not None else {},
        )
