"""V3 explainability package: permutation importance, SHAP/LIME graceful
degradation, confidence heuristic, report builder, JSON/HTML exports.

Pure-stdlib paths only — runs green whether or not shap/lime are installed
(their absence is itself one of the tested behaviours).
"""

import random
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.services.analytics.explain import Explanation, ExplanationFactor
from app.services.analytics.explainability import (
    AdvancedExplanation,
    PermutationImportance,
    ShapExplainer,
    build_report,
    from_json,
    global_importance_from_model,
    model_confidence,
    save_html,
    save_json,
    to_html,
    to_json,
)
from app.services.analytics.features import FEATURE_NAMES, FeatureVector

T0 = datetime(2026, 7, 15, 8, 0, 0)
N = len(FEATURE_NAMES)
IDX_SPEED = FEATURE_NAMES.index("speed_mps")
IDX_BATTERY = FEATURE_NAMES.index("battery_pct")


def linear_score(X: list[list[float]]) -> list[float]:
    """Deterministic score depending ONLY on speed_mps and battery_pct."""
    return [0.1 * row[IDX_SPEED] + 0.004 * row[IDX_BATTERY] for row in X]


def make_background(n: int = 40, seed: int = 0) -> list[list[float]]:
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        row = [rng.uniform(0.0, 1.0) for _ in range(N)]
        row[IDX_SPEED] = rng.uniform(0.0, 4.0)
        row[IDX_BATTERY] = rng.uniform(20.0, 100.0)
        rows.append(row)
    return rows


X_BG = make_background()

FV = FeatureVector(
    device_id="DEV-1", timestamp=T0, speed_mps=3.5, battery_pct=90.0, gap_s=10.0
)


# ── Permutation importance ──

def test_permutation_importance_ranks_true_drivers_first():
    results = PermutationImportance(linear_score, n_repeats=5, seed=42).compute(X_BG)
    assert {r.feature for r in results[:2]} == {"speed_mps", "battery_pct"}
    # every other feature has exactly zero influence on the stub score
    assert all(r.importance <= 1e-12 for r in results[2:])
    assert all(r.importance >= 0.0 and r.std >= 0.0 for r in results)


def test_permutation_importance_deterministic_with_same_seed():
    a = PermutationImportance(linear_score, n_repeats=3, seed=7).compute(X_BG)
    b = PermutationImportance(linear_score, n_repeats=3, seed=7).compute(X_BG)
    assert [(r.feature, r.importance, r.std) for r in a] == [
        (r.feature, r.importance, r.std) for r in b
    ]


def test_permutation_importance_rejects_bad_input():
    pi = PermutationImportance(linear_score)
    with pytest.raises(ValueError):
        pi.compute([[1.0] * N])  # a single row cannot be shuffled meaningfully
    with pytest.raises(ValueError):
        pi.compute([[1.0, 2.0], [3.0, 4.0]])  # wrong width


def test_global_importance_prefers_native_feature_importances():
    native = [0.0] * N
    native[IDX_BATTERY] = 0.9
    native[IDX_SPEED] = 0.5
    model = SimpleNamespace(
        feature_names=list(FEATURE_NAMES),
        _pipeline=SimpleNamespace(named_steps={"model": SimpleNamespace(feature_importances_=native)}),
    )
    results = global_importance_from_model(model)
    assert results[0].feature == "battery_pct" and results[1].feature == "speed_mps"
    assert results[0].std == 0.0


def test_global_importance_falls_back_to_permutation():
    model = SimpleNamespace(feature_names=list(FEATURE_NAMES), score=linear_score)
    results = global_importance_from_model(model, X_background=X_BG, n_repeats=3, seed=1)
    assert {r.feature for r in results[:2]} == {"speed_mps", "battery_pct"}
    with pytest.raises(ValueError):
        global_importance_from_model(model)  # fallback needs a background set


# ── Confidence heuristic ──

def test_confidence_far_and_stable_beats_near_and_jittery():
    stable_far = model_confidence(
        0.2, score_fn=lambda X: [0.2] * len(X), x=[1.0] * N
    )
    # score_fn hypersensitive to feature 0 → jitter makes the score fly around
    jittery_near = model_confidence(
        0.96,
        score_fn=lambda X: [max(0.0, min(1.0, 0.96 + 10.0 * (row[0] - 1.0))) for row in X],
        x=[1.0] * N,
    )
    assert 0.0 <= jittery_near <= 1.0 and 0.0 <= stable_far <= 1.0
    assert stable_far > jittery_near


def test_confidence_margin_only_and_calibration_hint():
    at_threshold = model_confidence(0.97)
    far = model_confidence(0.0)
    assert far > at_threshold
    # calibration_hint moves the decision threshold
    assert model_confidence(0.5, calibration_hint=0.5) == 0.0


# ── SHAP/LIME degradation ──

def test_shap_unavailable_is_graceful(monkeypatch):
    monkeypatch.setitem(sys.modules, "shap", None)  # forces ImportError on import
    avail = ShapExplainer.availability()
    assert avail.available is False and avail.reason
    result = ShapExplainer.explain_one(linear_score, FV.as_list(), X_BG)
    assert result.available is False
    assert result.reason
    assert result.contributions == []


def test_report_degrades_to_permutation_when_shap_hidden(monkeypatch):
    monkeypatch.setitem(sys.modules, "shap", None)
    report = build_report(linear_score, FV, X_BG, method="shap")
    assert report.method == "permutation"


# ── Report builder ──

def test_build_report_auto():
    report = build_report(linear_score, FV, X_BG, method="auto")
    assert report.method in {"shap", "permutation"}
    assert report.device_id == "DEV-1"
    assert 0.0 <= report.score <= 1.0
    assert 0.0 <= report.model_confidence <= 1.0
    assert len(report.contributions) == N
    assert report.why and report.how
    by_feature = {c.feature: c for c in report.contributions}
    # speed 3.5 is above the background mean (~2) → pushes the score up
    assert by_feature["speed_mps"].contribution > 0
    assert by_feature["speed_mps"].direction == "hausse"
    # features the stub ignores contribute nothing
    assert by_feature["turn_deg"].direction == "neutre"


def test_build_report_merges_v2_explanation():
    v2 = Explanation(
        anomaly_id="a1",
        rule_id="SPEED_ANOMALY",
        device_id="DEV-1",
        at=T0,
        summary="Vitesse anormale détectée",
        factors=[
            ExplanationFactor(
                source="rule", factor="Règle SPEED_ANOMALY",
                detail="Vitesse 3.5 m/s au-dessus du seuil 3.0", weight=1.0,
            )
        ],
    )
    report = build_report(linear_score, FV, X_BG, method="permutation", v2_explanation=v2)
    assert report.anomaly_id == "a1"
    assert report.rule_id == "SPEED_ANOMALY"
    assert report.v2_summary == "Vitesse anormale détectée"
    assert report.why[0] == "Vitesse 3.5 m/s au-dessus du seuil 3.0"
    assert len(report.why) > 1  # V2 factors then model contributions


# ── Exports ──

def test_json_export_round_trips():
    report = build_report(linear_score, FV, X_BG, method="permutation")
    restored = from_json(to_json(report))
    assert isinstance(restored, AdvancedExplanation)
    assert restored == report


def test_html_export_is_self_contained():
    report = build_report(linear_score, FV, X_BG, method="permutation")
    html_out = to_html(report)
    assert "<svg" in html_out
    assert "speed_mps" in html_out          # raw feature key (table + tooltip)
    assert "vitesse (m/s)" in html_out      # French label
    assert "http" not in html_out           # zero external references
    assert "prefers-color-scheme" in html_out


def test_save_helpers(tmp_path):
    report = build_report(linear_score, FV, X_BG, method="permutation")
    jp = save_json(report, tmp_path / "rapport.json")
    hp = save_html(report, tmp_path / "rapport.html")
    assert jp.exists() and jp.stat().st_size > 0
    assert hp.exists() and "<svg" in hp.read_text(encoding="utf-8")
