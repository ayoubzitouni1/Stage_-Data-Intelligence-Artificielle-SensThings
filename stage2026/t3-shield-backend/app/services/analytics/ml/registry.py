"""Model registry: create by name, load a directory of fitted models."""

import logging
import os

from app.services.analytics.ml.base import MLModel

logger = logging.getLogger(__name__)

MODEL_NAMES = ["isolation_forest", "lof", "ocsvm", "autoencoder"]


def create_model(name: str, **params) -> MLModel:
    from app.services.analytics.ml.models import (
        AutoEncoderModel,
        IsolationForestModel,
        LocalOutlierFactorModel,
        OneClassSVMModel,
    )

    registry = {
        "isolation_forest": IsolationForestModel,
        "lof": LocalOutlierFactorModel,
        "ocsvm": OneClassSVMModel,
        "autoencoder": AutoEncoderModel,
    }
    if name not in registry:
        raise ValueError(f"Modèle inconnu '{name}' — choix: {MODEL_NAMES}")
    return registry[name](**params)


def load_models(directory: str) -> list[MLModel]:
    """Load every <name>.joblib found in `directory`. Missing dir → []."""
    models: list[MLModel] = []
    if not os.path.isdir(directory):
        return models
    for name in MODEL_NAMES:
        path = os.path.join(directory, f"{name}.joblib")
        if os.path.exists(path):
            try:
                models.append(create_model(name).load(path))
                logger.info("Loaded ML model %s from %s", name, path)
            except Exception:
                logger.exception("Failed to load model %s (skipped)", name)
    return models
