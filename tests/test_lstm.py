"""LSTM temporal autoencoder package: windows, model math, training,
scoring, persistence, engine integration, CLI and evaluation.

Requires numpy (requirements-ml.txt) — skipped cleanly if absent.
No Mongo, no Redis; everything runs on the pure cores.
"""

import csv
import math
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from app.services.analytics.dataset import ALL_COLUMNS
from app.services.analytics.features import FEATURE_NAMES, FeatureExtractor
from app.services.analytics.ml.lstm import (
    LSTMAutoencoder,
    LSTMConfig,
    LSTMTemporalDetector,
    MinMaxNormalizer,
    Predictor,
    SequenceDatasetBuilder,
    Trainer,
    WindowGenerator,
    evaluate,
    load_predictor,
    save_predictor,
)
from app.services.anomaly import AnomalyEngine
from app.services.anomaly.events import Position, TelemetryEvent

T0 = datetime(2026, 7, 15, 8, 0, 0)
N_FEATURES = len(FEATURE_NAMES)
CONSTANT_FEATURE = 10  # index of "healthy" — kept constant in synthetic data

REPO_ROOT = Path(__file__).resolve().parents[1]


# ── Synthetic data ────────────────────────────────────────────────────────────

def make_normal_rows(n: int, seed: int = 7) -> list[list[float]]:
    """Smooth multi-sinusoid rows (speed cadence style) + small noise."""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        row = []
        for j in range(N_FEATURES):
            if j == CONSTANT_FEATURE:
                row.append(1.0)
                continue
            base = 1.0 + (j % 5) * 0.5
            amp = 0.4 + 0.1 * (j % 3)
            period = 20.0 + 2.0 * j
            row.append(base + amp * math.sin(2 * math.pi * i / period + 0.7 * j)
                       + rng.gauss(0.0, 0.02))
        rows.append(row)
    return rows


def spike_window(w: list[list[float]]) -> list[list[float]]:
    out = [list(r) for r in w]
    for t in range(6, 10):
        out[t] = [v * 6.0 for v in out[t]]
    return out


def frozen_window(w: list[list[float]]) -> list[list[float]]:
    return [list(w[0]) for _ in w]


def shuffled_window(w: list[list[float]], seed: int) -> list[list[float]]:
    out = [list(r) for r in w]
    random.Random(seed).shuffle(out)
    return out


CFG = LSTMConfig(window_size=16, stride=1, hidden_size=12, latent_size=6,
                 epochs=25, seed=42, min_train_windows=64)


@pytest.fixture(scope="module")
def trained():
    """One shared training run: (predictor, trainer, holdout windows, elapsed s)."""
    windows = WindowGenerator(CFG.window_size, CFG.stride).generate(make_normal_rows(320, seed=7))
    trainer = Trainer(CFG)
    t0 = time.perf_counter()
    predictor = trainer.train(windows)
    elapsed = time.perf_counter() - t0
    holdout = WindowGenerator(CFG.window_size, CFG.stride).generate(make_normal_rows(90, seed=99))
    return predictor, trainer, holdout, elapsed


# ── Windows & normalizer ─────────────────────────────────────────────────────

def test_window_generation_shapes_and_stride():
    rows = make_normal_rows(50)
    windows = WindowGenerator(16, 4).generate(rows)
    assert len(windows) == (50 - 16) // 4 + 1
    assert all(len(w) == 16 and all(len(r) == N_FEATURES for r in w) for w in windows)
    # Stride offsets: window k starts at row 4k.
    assert windows[2][0] == rows[8]
    # FeatureVector inputs are coerced through as_list().
    from app.services.analytics.features import FeatureVector

    fvs = [FeatureVector(device_id="D", timestamp=T0, speed_mps=float(i)) for i in range(6)]
    (fv_window,) = WindowGenerator(6, 1).generate(fvs)
    assert fv_window[3][0] == 3.0 and len(fv_window[3]) == N_FEATURES


def test_normalizer_fit_transform_and_state_roundtrip():
    windows = WindowGenerator(16, 1).generate(make_normal_rows(60))
    norm = MinMaxNormalizer().fit(windows)
    transformed = norm.transform(windows[5])
    flat = [v for row in transformed for v in row]
    assert all(-1e-9 <= v <= 1.0 + 1e-9 for v in flat)
    # Constant feature: no div-by-zero, normalises to exactly 0.
    assert all(row[CONSTANT_FEATURE] == 0.0 for row in transformed)
    # inverse_transform recovers the original values.
    back = norm.inverse_transform(transformed)
    for orig_row, back_row in zip(windows[5], back):
        assert all(abs(a - b) < 1e-9 for a, b in zip(orig_row, back_row))
    # Persistable state round-trip → identical transform.
    restored = MinMaxNormalizer.from_state(norm.get_state())
    assert restored.transform(windows[7]) == norm.transform(windows[7])


# ── Model math ───────────────────────────────────────────────────────────────

def test_gradients_match_numerical_check():
    """BPTT correctness: analytic gradients vs central finite differences."""
    cfg = LSTMConfig(hidden_size=4, latent_size=3, seed=0)
    model = LSTMAutoencoder(n_features=3, config=cfg)
    rng = np.random.default_rng(1)
    x = rng.uniform(0.0, 1.0, size=(2, 5, 3))
    _, grads = model.loss_and_grads(x)
    params = model._ensure_params()
    eps = 1e-6
    for name in ("enc_Wx", "enc_Wh", "enc_b", "W_lat", "b_lat",
                 "dec_Wx", "dec_Wh", "dec_b", "W_out", "b_out"):
        flat = params[name].reshape(-1)
        for idx in rng.choice(flat.size, size=min(3, flat.size), replace=False):
            orig = flat[idx]
            flat[idx] = orig + eps
            up, _ = model.loss_and_grads(x)
            flat[idx] = orig - eps
            down, _ = model.loss_and_grads(x)
            flat[idx] = orig
            numeric = (up - down) / (2 * eps)
            analytic = grads[name].reshape(-1)[idx]
            assert abs(numeric - analytic) < 1e-6 + 1e-4 * abs(numeric), name


def test_training_reduces_reconstruction_error():
    windows = WindowGenerator(16, 1).generate(make_normal_rows(120, seed=3))
    norm = MinMaxNormalizer().fit(windows)
    x = np.asarray([norm.transform(w) for w in windows])
    model = LSTMAutoencoder(n_features=N_FEATURES,
                            config=LSTMConfig(hidden_size=10, latent_size=6, seed=1))
    err_before = float(model.errors(x).mean())
    for _ in range(8):
        for start in range(0, len(x), 32):
            model.train_batch(x[start:start + 32])
    err_after = float(model.errors(x).mean())
    assert err_after < err_before * 0.7


def test_model_is_deterministic_given_seed():
    windows = WindowGenerator(16, 1).generate(make_normal_rows(80, seed=5))
    norm = MinMaxNormalizer().fit(windows)
    x = np.asarray([norm.transform(w) for w in windows])
    errs = []
    for _ in range(2):
        model = LSTMAutoencoder(n_features=N_FEATURES,
                                config=LSTMConfig(hidden_size=8, latent_size=4, seed=9))
        for start in range(0, len(x), 32):
            model.train_batch(x[start:start + 32])
        errs.append(model.errors(x))
    assert np.array_equal(errs[0], errs[1])


# ── Trainer & scoring ────────────────────────────────────────────────────────

def test_trainer_refuses_too_few_windows():
    with pytest.raises(ValueError):
        Trainer(CFG).train(WindowGenerator(16, 1).generate(make_normal_rows(20)))


def test_trainer_early_stopping_history(trained):
    _, trainer, _, elapsed = trained
    assert 1 <= trainer.epochs_run <= CFG.epochs
    assert len(trainer.history) == trainer.epochs_run
    assert {"epoch", "train_loss", "val_loss"} <= set(trainer.history[0])
    # CPU budget promise: seconds, not minutes.
    assert elapsed < 30.0


def test_normal_scores_low_anomalous_scores_high(trained):
    predictor, _, holdout, _ = trained
    normal_scores = [predictor.score_window(w) for w in holdout]
    normal_mean = sum(normal_scores) / len(normal_scores)
    assert all(0.0 <= s <= 1.0 for s in normal_scores)
    assert normal_mean < 0.85

    base = holdout[:20]
    for label, mutate in (
        ("spike", lambda w: spike_window(w)),
        ("frozen", lambda w: frozen_window(w)),
        ("shuffled", lambda w: shuffled_window(w, seed=11)),
    ):
        scores = [predictor.score_window(mutate(w)) for w in base]
        mean = sum(scores) / len(scores)
        assert mean > normal_mean, f"{label}: {mean} <= {normal_mean}"
    spike_mean = sum(predictor.score_window(spike_window(w)) for w in base) / len(base)
    assert spike_mean > 0.9

    # raw_error is the uncalibrated signal behind the CDF score.
    assert predictor.raw_error(spike_window(base[0])) > predictor.raw_error(base[0])


def test_predictor_refuses_until_fitted():
    predictor = Predictor(LSTMConfig(window_size=8))
    assert not predictor.fitted
    with pytest.raises(RuntimeError):
        predictor.score_window([[0.0] * N_FEATURES] * 8)


def test_predictor_rejects_wrong_window_length(trained):
    predictor, _, holdout, _ = trained
    with pytest.raises(ValueError):
        predictor.score_window(holdout[0][:-1])


# ── Persistence ──────────────────────────────────────────────────────────────

def test_persistence_roundtrip_identical_scores(trained, tmp_path):
    predictor, _, holdout, _ = trained
    model_dir = str(tmp_path / "model")
    path = save_predictor(predictor, model_dir)
    assert os.path.isfile(path)
    restored = load_predictor(model_dir)
    assert restored.fitted
    for w in holdout[:10]:
        assert abs(restored.score_window(w) - predictor.score_window(w)) < 1e-12
        assert abs(restored.raw_error(w) - predictor.raw_error(w)) < 1e-12
    assert restored.config == predictor.config


def test_persistence_feature_names_mismatch_raises(trained, tmp_path):
    import joblib

    predictor, _, _, _ = trained
    model_dir = str(tmp_path / "model")
    path = save_predictor(predictor, model_dir)
    blob = joblib.load(path)
    blob["feature_names"] = ["speed_mps", "not_a_real_feature"]
    joblib.dump(blob, path)
    with pytest.raises(ValueError, match="feature mismatch"):
        load_predictor(model_dir)


# ── Rule / engine integration ────────────────────────────────────────────────

def make_walk_events(n: int, device_id: str = "LSTM-DEV") -> list[TelemetryEvent]:
    """Deterministic normal patrol: steady back-and-forth walk, slow battery decay."""
    events = []
    x, direction = 3.0, 1
    for i in range(n):
        x += direction * 5.0
        if x > 50.0 or x < 3.0:
            direction *= -1
            x = max(3.0, min(50.0, x))
        events.append(TelemetryEvent(
            device_id=device_id,
            timestamp=T0 + timedelta(seconds=10 * (i + 1)),
            position=Position(x=x, y=5.0),
            mobile_battery_level=max(20, 95 - i // 5),
        ))
    return events


def collect_feature_rows(events: list[TelemetryEvent]) -> list[list[float]]:
    """Extract rows exactly like the detector does (post-add_event state)."""
    engine = AnomalyEngine(rules=[])
    extractor = FeatureExtractor()
    rows = []
    for ev in events:
        engine.process_event(ev)
        state = engine.store.get(ev.device_id)
        rows.append(extractor.extract(state, ev, state.last_metrics).as_list())
    return rows


def test_rule_abstains_when_predictor_unfitted():
    engine = AnomalyEngine(rules=[])
    rule = LSTMTemporalDetector(Predictor(LSTMConfig(window_size=8)), FeatureExtractor())
    engine.register_rule(rule)
    for ev in make_walk_events(20):
        assert engine.process_event(ev) == []


def test_rule_fires_on_anomalous_pattern_in_real_engine():
    cfg = LSTMConfig(window_size=16, hidden_size=10, latent_size=6, epochs=12,
                     seed=1, min_train_windows=64)
    events = make_walk_events(160)
    windows = SequenceDatasetBuilder(cfg).windows_from_rows(collect_feature_rows(events))
    predictor = Trainer(cfg).train(windows)

    engine = AnomalyEngine(rules=[])
    rule = LSTMTemporalDetector(predictor, FeatureExtractor(), threshold=0.9999)
    rule.cooldown_s = 0.0  # let every over-threshold window emit in this test
    engine.register_rule(rule)
    assert rule.rule_id == "ML_LSTM_TEMPORAL_ANOMALY"
    assert rule.title == "Anomalie temporelle (LSTM)"

    # Warm-up: fewer than window_size rows buffered → hard abstention.
    for ev in events[:15]:
        assert engine.process_event(ev) == []

    # Normal continuation (exact replay of training data) → at most noise.
    normal_emissions = []
    for ev in events[15:40]:
        normal_emissions.extend(engine.process_event(ev))
    assert len(normal_emissions) <= 1

    # Anomalous pattern: teleports + battery crash + sensor errors.
    detected = []
    last_t = events[39].timestamp
    for k in range(12):
        detected.extend(engine.process_event(TelemetryEvent(
            device_id="LSTM-DEV",
            timestamp=last_t + timedelta(seconds=10 * (k + 1)),
            position=Position(x=48.0 if k % 2 == 0 else 3.0,
                              y=2.0 if k % 2 == 0 else 45.0),
            mobile_battery_level=3,
            device_status="sensor error",
            app_status="crashed",
        )))
    hits = [a for a in detected if a.rule_id == "ML_LSTM_TEMPORAL_ANOMALY"]
    assert hits, "anomalous pattern must trigger the LSTM rule"
    assert hits[0].details["score"] >= 0.9999
    assert hits[0].details["threshold"] == 0.9999
    assert hits[0].category == "behavior"


# ── Dataset CSV + CLI ────────────────────────────────────────────────────────

def write_dataset_csv(path: Path) -> None:
    """V2 dataset layout: two devices, three labeled rows breaking one run."""
    rows_d1 = make_normal_rows(170, seed=5)
    rows_d2 = make_normal_rows(40, seed=6)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(ALL_COLUMNS)
        for i, feats in enumerate(rows_d1):
            anomalous = i in (80, 81, 82)
            w.writerow([
                (T0 + timedelta(seconds=10 * i)).isoformat(), "D1", "client-1", "",
                *feats,
                "SPEED_ANOMALY" if anomalous else "",
                1 if anomalous else 0,
                "medium" if anomalous else "",
                "rules" if anomalous else "none",
            ])
        for i, feats in enumerate(rows_d2):
            w.writerow([
                (T0 + timedelta(seconds=10 * i)).isoformat(), "D2", "client-1", "",
                *feats, "", 0, "", "none",
            ])


def test_dataset_builder_excludes_anomalous_rows_and_splits_runs(tmp_path):
    csv_path = tmp_path / "dataset.csv"
    write_dataset_csv(csv_path)
    cfg = LSTMConfig(window_size=12, stride=1)
    windows = SequenceDatasetBuilder(cfg).windows_from_csv(str(csv_path))
    # D1 splits into runs of 80 and 87 normal rows (never bridged over the
    # 3 anomalous rows), D2 is one run of 40: 69 + 76 + 29 windows.
    assert len(windows) == 69 + 76 + 29
    assert all(len(w) == 12 and len(w[0]) == N_FEATURES for w in windows)


def test_train_cli_end_to_end(tmp_path, capsys):
    from app.services.analytics.ml.lstm import train_cli

    csv_path = tmp_path / "dataset.csv"
    write_dataset_csv(csv_path)
    out_dir = tmp_path / "model"
    rc = train_cli.main([
        "--input", str(csv_path), "--output", str(out_dir),
        "--window", "12", "--epochs", "5", "--hidden", "8", "--latent", "4",
    ])
    assert rc == 0
    printed = capsys.readouterr().out
    assert "fenêtres normales" in printed and "Modèle sauvegardé" in printed
    restored = load_predictor(str(out_dir))
    assert restored.fitted
    assert restored.config.window_size == 12
    assert 0.0 <= restored.score_window(make_normal_rows(12, seed=5)) <= 1.0


# ── Evaluation ───────────────────────────────────────────────────────────────

def test_evaluation_metrics_sanity(trained):
    predictor, _, holdout, _ = trained
    anomalous = [spike_window(w) for w in holdout[:20]]
    report = evaluate(predictor, holdout, anomalous)
    for key in ("precision", "recall", "f1", "fpr", "tp", "fp", "fn", "tn",
                "auc", "threshold", "n_normal", "n_anomalous"):
        assert key in report
    assert report["tp"] + report["fn"] == len(anomalous)
    assert report["fp"] + report["tn"] == len(holdout)
    assert report["auc"] >= 0.9
    assert report["recall"] >= 0.8
    assert report["fpr"] <= 0.2
    assert report["anomalous_mean_score"] > report["normal_mean_score"]


# ── Lazy imports ─────────────────────────────────────────────────────────────

def test_package_imports_without_numpy():
    """Every submodule must import on a Python where numpy is unavailable."""
    code = """
import sys

class NumpyBlocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "numpy" or fullname.startswith("numpy."):
            raise ImportError("numpy blocked by test")
        return None

sys.meta_path.insert(0, NumpyBlocker())
import importlib
for mod in (
    "app.services.analytics.ml.lstm",
    "app.services.analytics.ml.lstm.config",
    "app.services.analytics.ml.lstm.windows",
    "app.services.analytics.ml.lstm.model",
    "app.services.analytics.ml.lstm.dataset",
    "app.services.analytics.ml.lstm.trainer",
    "app.services.analytics.ml.lstm.predictor",
    "app.services.analytics.ml.lstm.persistence",
    "app.services.analytics.ml.lstm.rule",
    "app.services.analytics.ml.lstm.evaluation",
    "app.services.analytics.ml.lstm.train_cli",
):
    importlib.import_module(mod)
print("LAZY-OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "LAZY-OK" in result.stdout
