"""LSTM temporal autoencoder — the V3 sequence-anomaly package.

The models in analytics/ml/models.py score each FeatureVector in isolation;
this package scores the *trajectory*: overlapping windows of consecutive
FeatureVectors are reconstructed by a pure-NumPy LSTM autoencoder trained on
normal sequences only, and the per-window reconstruction error — calibrated
to [0,1] by the same empirical-CDF convention as ml/base.py — becomes the
anomaly score of the ML_LSTM_TEMPORAL_ANOMALY rule.

Pipeline:  FeatureVector stream → WindowGenerator → MinMaxNormalizer →
LSTMAutoencoder → reconstruction MSE → CDF score → LSTMTemporalDetector.

Conventions inherited from the platform:
  - pure core: no Beanie/Redis/FastAPI/app.config imports anywhere;
  - numpy/joblib imported lazily — the package imports on a bare Python;
  - scores in [0,1], higher = more anomalous;
  - joblib persistence with the FEATURE_NAMES guard;
  - French user-facing strings, English code.

Typical use:

    windows = SequenceDatasetBuilder(config).windows_from_csv("dataset.csv")
    predictor = Trainer(config).train(windows)
    save_predictor(predictor, "models/lstm")
    engine.register_rule(LSTMTemporalDetector(predictor, FeatureExtractor()))
"""

from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.dataset import SequenceDatasetBuilder
from app.services.analytics.ml.lstm.evaluation import evaluate
from app.services.analytics.ml.lstm.model import LSTMAutoencoder
from app.services.analytics.ml.lstm.persistence import load as load_predictor
from app.services.analytics.ml.lstm.persistence import save as save_predictor
from app.services.analytics.ml.lstm.predictor import Predictor
from app.services.analytics.ml.lstm.rule import LSTMTemporalDetector
from app.services.analytics.ml.lstm.trainer import Trainer
from app.services.analytics.ml.lstm.windows import MinMaxNormalizer, WindowGenerator

__all__ = [
    "LSTMAutoencoder",
    "LSTMConfig",
    "LSTMTemporalDetector",
    "MinMaxNormalizer",
    "Predictor",
    "SequenceDatasetBuilder",
    "Trainer",
    "WindowGenerator",
    "evaluate",
    "load_predictor",
    "save_predictor",
]
