# LSTM Temporal Autoencoder (`app/services/analytics/ml/lstm/`)

V3 Part 3 — sequence-level anomaly detection. The V2 models
(`analytics/ml/models.py`) score each `FeatureVector` in isolation; this
package scores the **trajectory**: a window of consecutive feature vectors is
reconstructed by an LSTM autoencoder trained on normal sequences only, and a
window whose temporal dynamics the model has never seen reconstructs badly.

Pure NumPy (forward + BPTT + Adam implemented by hand — no torch/tf, see
`v3-architecture.md` §6), pure core (no Beanie/Redis/FastAPI/`app.config`),
lazy imports (the package imports on a Python without numpy installed).

## Pipeline

```
TelemetryEvent stream (per device)
        │  FeatureExtractor.extract()          (features.py — the ONE feature contract)
        ▼
FeatureVector.as_list()  — 20 floats in FEATURE_NAMES order
        │  WindowGenerator(window_size=16, stride)      windows.py
        ▼
overlapping windows (16 × 20)
        │  MinMaxNormalizer (fitted on TRAINING windows, state persisted)
        ▼
normalised window ∈ ~[0,1]
        │  LSTMAutoencoder: enc LSTM → latent → repeat → dec LSTM → x̂      model.py
        ▼
reconstruction error = MSE(x̂, x)          higher = more anomalous
        │  empirical CDF vs training errors  (same convention as ml/base.py)
        ▼
score ∈ [0,1] ── ≥ threshold ──► LSTMTemporalDetector emits
                                 ML_LSTM_TEMPORAL_ANOMALY ("Anomalie temporelle (LSTM)")
```

Architecture: encoder LSTM (hidden `H`) → last hidden state → linear → latent
(`L`) → latent repeated `T` times feeds a decoder LSTM (hidden `H`) → linear →
reconstruction. Forget-gate bias +1, global gradient-norm clipping,
`np.random.default_rng(seed)` everywhere → fully deterministic runs.

## Module map

| Module | Role |
|---|---|
| `config.py` | `LSTMConfig` — every knob, travels with the saved model |
| `windows.py` | `WindowGenerator` (rows → overlapping windows), `MinMaxNormalizer` (persistable mins/maxs, constant-feature safe) |
| `model.py` | `LSTMAutoencoder` — pure NumPy forward/BPTT/Adam, `errors()` = per-window MSE |
| `dataset.py` | `SequenceDatasetBuilder` — normal-only windows from rows or the V2 dataset CSV (`analytics/dataset.py` layout); anomalous rows break runs, never bridged |
| `trainer.py` | `Trainer` — val split + early stopping on val-loss plateau, best-epoch restore, CDF calibration (cap 2000) → returns `Predictor` |
| `predictor.py` | `Predictor` — `raw_error()` / `score_window()` ∈ [0,1]; refuses to score unfitted |
| `persistence.py` | `save(predictor, dir)` / `load(dir)` via joblib + FEATURE_NAMES guard (raises `ValueError` on layout mismatch, mirror of `ml/base.py`) |
| `rule.py` | `LSTMTemporalDetector(BaseMLDetector)` — the engine rule |
| `train_cli.py` | offline training CLI |
| `evaluation.py` | P/R/F1/FPR at threshold + rank-based AUC (pure Python) |

## Configuration (`LSTMConfig`)

| Field | Default | Meaning |
|---|---|---|
| `window_size` | 16 | timesteps per window (≤ 64 by design) |
| `stride` | 1 | step between window starts |
| `hidden_size` | 16 | LSTM hidden units (encoder & decoder) |
| `latent_size` | 8 | bottleneck dimension |
| `epochs` | 30 | max epochs (early stopping may end sooner) |
| `learning_rate` | 0.01 | Adam step size |
| `batch_size` | 32 | |
| `seed` | 42 | init + shuffling determinism |
| `clip_norm` | 5.0 | global gradient-norm clip |
| `val_split` / `patience` / `min_delta` | 0.2 / 5 / 1e-5 | early stopping |
| `threshold` | 0.97 | CDF score above which the rule emits |
| `min_train_windows` | 64 | refuse to train below this |

## Training CLI

```bash
python -m app.services.analytics.ml.lstm.train_cli \
    --input dataset.csv --output models/lstm \
    [--window 16 --stride 1 --hidden 16 --latent 8 --epochs 30 \
     --lr 0.01 --batch 32 --seed 42 --threshold 0.97 --min-train-windows 64]
```

`--input` is the CSV written by `analytics/dataset.py`
(`CONTEXT + FEATURE_NAMES + LABELS` columns). Only rows with an empty
`anomaly_rules` label are used (one-class training); rows are grouped per
device, sorted by timestamp, and a labeled row splits the sequence in two —
windows never span an excluded row. The output directory contains
`lstm_autoencoder.joblib` (weights + normalizer state + calibration + config
+ feature names) and loads with `load_predictor(dir)`.

## Plugging the rule into the engine

```python
from app.services.analytics.features import FeatureExtractor
from app.services.analytics.ml.lstm import LSTMTemporalDetector, load_predictor

predictor = load_predictor("models/lstm")          # or Trainer(cfg).train(windows)
engine.register_rule(LSTMTemporalDetector(predictor, FeatureExtractor()))
```

"A detector IS a rule": cooldowns, persistence, WebSocket publication, API
and demo UI apply unchanged. The detector keeps one `deque` of feature rows
per device (bounded at `window_size`) and:

- **abstains** (`score() → None`) while the predictor is unfitted or the
  device has fewer than `window_size` buffered rows (warm-up);
- otherwise scores the latest window; `BaseMLDetector.on_event` emits when
  the score reaches the threshold, with `score` and `threshold` in
  `details`. Rule id `ML_LSTM_TEMPORAL_ANOMALY`, category `behavior`,
  severity `medium`, title « Anomalie temporelle (LSTM) ».

In V3 the registration is gated by `LSTM_ENABLED` (default OFF) with the
model directory taken from `LSTM_MODEL_DIR` — done in the V3 worker, never
in this package.

## Evaluation methodology

```python
from app.services.analytics.ml.lstm import evaluate
report = evaluate(predictor, normal_windows, anomalous_windows)   # threshold optional
```

Normal windows are label 0, anomalous label 1; predicted anomalous when
`score ≥ threshold`. The report contains `tp/fp/fn/tn`,
`precision/recall/f1/fpr` (3-decimal, same shape as
`analytics/evaluation.py`), mean scores per class, and `auc` — the
threshold-free Mann-Whitney statistic `P(score_anomalous > score_normal)`
(0.5 = coin flip, 1.0 = perfect separation). Because calibration is an
empirical CDF over training windows, ~`(1 - threshold)` of *normal* windows
score above the threshold by construction: judge models on AUC + FPR at the
operating threshold, not on raw counts.

Tests (`tests/test_lstm.py`) also gate correctness structurally: analytic
BPTT gradients are checked against central finite differences, and the rule
is exercised through a real `AnomalyEngine` (warm-up abstention, then a
teleport/battery-crash pattern that must fire).
