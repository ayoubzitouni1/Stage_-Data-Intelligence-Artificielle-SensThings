"""Model persistence — save/load a Predictor as a model directory.

Mirrors ml/base.py: joblib payload + a feature-names guard that refuses to
load a model trained on a different FEATURE_NAMES layout (scoring it on
today's vectors would be silently wrong — fail loudly, retrain instead).

The unit of persistence is a DIRECTORY (not a bare file) so the MLOps
registry can version whole model dirs and future exports (ONNX, metadata
sidecars) land next to the joblib without changing callers.
"""

import os
from typing import Any

from app.services.analytics.features import FEATURE_NAMES
from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.model import LSTMAutoencoder
from app.services.analytics.ml.lstm.predictor import Predictor
from app.services.analytics.ml.lstm.windows import MinMaxNormalizer

MODEL_FILENAME = "lstm_autoencoder.joblib"


def _require_joblib() -> Any:
    try:
        import joblib
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "joblib requis pour la persistance du modèle LSTM: "
            "pip install -r requirements-ml.txt"
        ) from e
    return joblib


def save(predictor: Predictor, dir_path: str) -> str:
    """Persist a fitted Predictor into ``dir_path``; returns the file path."""
    if not predictor.fitted:
        raise RuntimeError("lstm_autoencoder: impossible de sauvegarder un predictor non entraîné")
    joblib = _require_joblib()
    os.makedirs(dir_path, exist_ok=True)
    path = os.path.join(dir_path, MODEL_FILENAME)
    assert predictor.model is not None and predictor.normalizer is not None
    joblib.dump(
        {
            "name": predictor.name,
            "config": predictor.config.as_dict(),
            "n_features": predictor.model.n_features,
            "weights": predictor.model.get_weights(),
            "normalizer": predictor.normalizer.get_state(),
            "calibration": list(predictor.calibration),
            "feature_names": list(predictor.feature_names),
        },
        path,
    )
    return path


def load(dir_path: str) -> Predictor:
    """Rebuild a Predictor from a model directory written by save()."""
    joblib = _require_joblib()
    path = os.path.join(dir_path, MODEL_FILENAME)
    blob: dict[str, Any] = joblib.load(path)
    if blob.get("feature_names") != list(FEATURE_NAMES):
        # Same refusal as ml/base.py load(): a model trained on another
        # feature layout must never score today's vectors.
        raise ValueError(
            f"lstm_autoencoder: feature mismatch — modèle entraîné sur "
            f"{blob.get('feature_names')}, features actuelles {list(FEATURE_NAMES)}. "
            f"Ré-entraîner."
        )
    config = LSTMConfig.from_dict(blob["config"])
    model = LSTMAutoencoder(n_features=int(blob["n_features"]), config=config)
    model.set_weights(blob["weights"])
    return Predictor(
        config=config,
        model=model,
        normalizer=MinMaxNormalizer.from_state(blob["normalizer"]),
        calibration=blob["calibration"],
        feature_names=blob["feature_names"],
    )


__all__ = ["MODEL_FILENAME", "load", "save"]
