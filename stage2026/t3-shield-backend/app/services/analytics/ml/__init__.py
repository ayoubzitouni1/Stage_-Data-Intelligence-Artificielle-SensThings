"""Pluggable ML anomaly models.

All models implement MLModel (fit / score / save / load) over the SAME input:
FeatureVector.as_list() in FEATURE_NAMES order. Scores are normalized to
[0, 1] via the empirical CDF of the training scores, so a 0.97 means "more
anomalous than 97 % of the training data" — comparable across model types.

sklearn/numpy are imported lazily: the rest of the analytics platform works
without them (see requirements-ml.txt).
"""

from app.services.analytics.ml.base import MLDetectorRule, MLModel, MLUnavailableError
from app.services.analytics.ml.registry import MODEL_NAMES, create_model, load_models

__all__ = [
    "MLDetectorRule",
    "MLModel",
    "MLUnavailableError",
    "MODEL_NAMES",
    "create_model",
    "load_models",
]
