"""Behaviour profiles (Welford) and risk scoring."""

from datetime import datetime, timedelta

from app.services.analytics.features import FeatureVector
from app.services.analytics.profile import BehaviorProfile
from app.services.analytics.risk import RiskScorer, risk_level
from app.services.anomaly.events import AnomalyEvent, Severity

T0 = datetime(2026, 7, 15, 9, 0, 0)


def fv(speed=1.0, i=0):
    return FeatureVector(device_id="D1", timestamp=T0 + timedelta(seconds=10 * i), speed_mps=speed)


def anomaly(severity=Severity.HIGH, at=T0, rule="ABNORMAL_SPEED"):
    return AnomalyEvent(
        device_id="D1", rule_id=rule, category="movement", severity=severity,
        title="t", message="m", detected_at=at,
    )


# ── Profile ──────────────────────────────────────────────────────────────────


def test_welford_matches_batch_stats():
    p = BehaviorProfile(device_id="D1")
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 2.5, 3.5, 1.5, 4.5, 2.0, 3.0, 2.8]
    for i, v in enumerate(values):
        p.update(fv(speed=v, i=i))
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    w = p.stats["speed_mps"]
    assert abs(w.mean - mean) < 1e-9
    assert abs(w.std - var**0.5) < 1e-9


def test_deviations_flags_outlier():
    p = BehaviorProfile(device_id="D1")
    for i in range(40):
        p.update(fv(speed=1.0 + (0.05 if i % 2 else -0.05), i=i))
    devs = p.deviations(fv(speed=3.0, i=99))
    assert devs and devs[0]["feature"] == "speed_mps"
    assert devs[0]["z"] > 3
    # Normal value → no deviation
    assert p.deviations(fv(speed=1.02, i=100)) == []


def test_profile_roundtrip_serialization():
    p = BehaviorProfile(device_id="D1")
    for i in range(15):
        p.update(fv(speed=1.0 + i * 0.1, i=i))
    restored = BehaviorProfile.from_dict(p.as_dict())
    assert restored.n_events == p.n_events
    assert abs(restored.stats["speed_mps"].mean - p.stats["speed_mps"].mean) < 1e-12
    assert abs(restored.stats["speed_mps"].std - p.stats["speed_mps"].std) < 1e-12


# ── Risk ─────────────────────────────────────────────────────────────────────


def test_risk_levels():
    assert risk_level(10) == "normal"
    assert risk_level(45) == "elevated"
    assert risk_level(70) == "high"
    assert risk_level(90) == "critical"


def test_risk_from_anomalies_and_decay():
    rs = RiskScorer(half_life_s=600)
    rs.add_anomalies([anomaly(Severity.CRITICAL, at=T0)])
    fresh = rs.compute("D1", T0)
    assert fresh.risk == 45.0  # full critical weight
    # One half-life later → half the weight
    later = rs.compute("D1", T0 + timedelta(seconds=600))
    assert abs(later.rule_component - 22.5) < 0.5
    # Far beyond max age → expired, back to 0
    gone = rs.compute("D1", T0 + timedelta(hours=2))
    assert gone.risk == 0.0


def test_risk_fuses_components_and_caps_at_100():
    rs = RiskScorer()
    rs.add_anomalies([anomaly(Severity.CRITICAL), anomaly(Severity.CRITICAL, rule="FORBIDDEN_ZONE"),
                      anomaly(Severity.HIGH, rule="ZONE_EXIT")])
    rs.set_ml_scores("D1", {"isolation_forest": 1.0})
    rs.set_deviations("D1", [{"feature": "speed_mps", "value": 5, "baseline_mean": 1,
                              "baseline_std": 0.1, "z": 10.0}])
    b = rs.compute("D1", T0)
    assert b.risk == 100.0
    assert b.level == "critical"
    assert b.ml_component == 30.0
    assert b.profile_component == 20.0
    assert b.active_anomalies[0]["severity"] == "critical"


def test_risk_ml_component_uses_max():
    rs = RiskScorer()
    rs.set_ml_scores("D1", {"weak": 0.1, "strong": 0.8})
    b = rs.compute("D1", T0)
    assert b.ml_component == 24.0  # 0.8 * 30


def test_ml_anomalies_attributed_to_ml_component_not_rules():
    """An ML detection must never show up as deterministic 'rule' risk, and
    must not be double-counted with the continuous ML score."""
    rs = RiskScorer()
    rs.add_anomalies([anomaly(Severity.MEDIUM, rule="ML_ISOLATION_FOREST")])
    rs.set_ml_scores("D1", {"isolation_forest": 0.99})
    b = rs.compute("D1", T0)
    assert b.rule_component == 0.0
    # max(0.99*30=29.7, decayed 14) capped at ml_weight → 29.7, not 43.7
    assert b.ml_component == 29.7
