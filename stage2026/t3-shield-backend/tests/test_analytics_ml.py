"""ML layer: training, scoring, persistence, adapter, evaluation.

Requires scikit-learn (requirements-ml.txt) — skipped cleanly if absent.
"""

import os
import random
import tempfile
import warnings
from datetime import datetime, timedelta

import pytest

sklearn = pytest.importorskip("sklearn")
warnings.filterwarnings("ignore")

from app.services.analytics import AnalyticsPipeline
from app.services.analytics.evaluation import evaluate_model, evaluate_scenarios
from app.services.analytics.ml import MODEL_NAMES, create_model
from app.services.anomaly.events import Position, TelemetryEvent

T0 = datetime(2026, 7, 15, 8, 0, 0)


def make_training_data(n=200):
    """Synthetic normal patrol feature rows via the pipeline itself."""
    pipe = AnalyticsPipeline()
    rng = random.Random(3)
    x, d = 3.0, 1
    for i in range(n):
        x += d * rng.uniform(4, 6)
        if x > 50 or x < 3:
            d *= -1
            x = max(3.0, min(50.0, x))
        pipe.process_event(TelemetryEvent(
            device_id="TRAIN", timestamp=T0 + timedelta(seconds=10 * (i + 1)),
            position=Position(x=x, y=5.0), mobile_battery_level=max(20, 95 - i // 5),
        ))
    X, y = pipe.dataset.feature_matrix()
    return [row for row, label in zip(X, y) if label == 0]


X_NORMAL = make_training_data()


@pytest.mark.parametrize("name", MODEL_NAMES)
def test_model_discriminates(name):
    model = create_model(name)
    model.fit(X_NORMAL)
    normal_score = model.score_one(X_NORMAL[50])
    weird = list(X_NORMAL[50])
    weird[0] *= 10  # speed ×10
    assert model.score_one(weird) > normal_score
    assert 0.0 <= normal_score <= 1.0


def test_model_save_load_roundtrip():
    model = create_model("isolation_forest")
    model.fit(X_NORMAL)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "isolation_forest.joblib")
        model.save(path)
        restored = create_model("isolation_forest").load(path)
        assert restored.fitted
        assert abs(restored.score_one(X_NORMAL[10]) - model.score_one(X_NORMAL[10])) < 1e-9


def test_ml_adapter_fires_as_engine_rule():
    model = create_model("isolation_forest")
    model.fit(X_NORMAL)
    pipe = AnalyticsPipeline(ml_models=[model])
    assert any(r.rule_id == "ML_ISOLATION_FOREST" for r in pipe.engine.rules)

    # Normal-ish walk then a wildly abnormal event.
    x = 3.0
    res = None
    for i in range(20):
        x += 5.0
        if x > 50:
            x = 3.0
        res = pipe.process_event(TelemetryEvent(
            device_id="D2", timestamp=T0 + timedelta(seconds=10 * (i + 1)),
            position=Position(x=x, y=5.0), mobile_battery_level=80,
        ))
    burst = pipe.process_event(TelemetryEvent(
        device_id="D2", timestamp=T0 + timedelta(seconds=202),
        position=Position(x=x + 8, y=5.0), mobile_battery_level=5,
        device_status="sensor error",
    ))
    assert "isolation_forest" in burst.risk.ml_scores
    assert burst.risk.ml_scores["isolation_forest"] > res.risk.ml_scores.get("isolation_forest", 0)


def test_unfitted_model_abstains():
    model = create_model("lof")  # not fitted
    pipe = AnalyticsPipeline(ml_models=[model])
    res = pipe.process_event(TelemetryEvent(
        device_id="D3", timestamp=T0, position=Position(x=1, y=1), mobile_battery_level=80,
    ))
    assert not any(a.rule_id.startswith("ML_") for a in res.anomalies)
    assert res.risk.ml_scores == {}


def test_evaluate_model_metrics_shape():
    model = create_model("isolation_forest")
    model.fit(X_NORMAL)
    y = [0] * len(X_NORMAL)
    report = evaluate_model(model, X_NORMAL, y, threshold=0.99)
    for key in ("precision", "recall", "f1", "fpr", "tp", "fp", "fn", "tn"):
        assert key in report
    assert report["fpr"] <= 0.05  # ≤5% of training data above the 0.99 CDF cut


def test_scenario_evaluation_is_perfect_for_rules():
    report = evaluate_scenarios()
    assert report.overall == {"precision": 1.0, "recall": 1.0, "f1": 1.0, "fpr": 0.0}
    assert report.n_scenarios == 14
