"""MLModel contract + the adapter that plugs any model into the rule engine.

Design decisions:
  - raw score convention: HIGHER = MORE ANOMALOUS (every wrapper converts).
  - normalization: empirical CDF against the training-set scores. Honest,
    model-agnostic, and gives every model the same [0,1] scale — a prereq
    for fusing them in the RiskScorer.
  - each model embeds its own StandardScaler (features live on wildly
    different scales: battery 0-100 vs speed 0-5).
  - persistence via joblib (save/load a directory of .joblib files).
"""

import bisect
import logging
from abc import ABC, abstractmethod

from app.services.analytics.features import FEATURE_NAMES, FeatureExtractor
from app.services.anomaly.detectors import BaseMLDetector
from app.services.anomaly.events import Severity

logger = logging.getLogger(__name__)

_CALIBRATION_MAX = 2000  # scores kept for the empirical CDF


class MLUnavailableError(RuntimeError):
    """scikit-learn is not installed — pip install -r requirements-ml.txt."""


def _require_sklearn():
    try:
        import sklearn  # noqa: F401
    except ImportError as e:
        raise MLUnavailableError(
            "scikit-learn requis pour les modèles ML: pip install -r requirements-ml.txt"
        ) from e


class MLModel(ABC):
    """Base for all anomaly models. Input = FeatureVector.as_list()."""

    name: str = "base"

    def __init__(self) -> None:
        self.fitted = False
        self._pipeline = None       # sklearn Pipeline(scaler, estimator)
        self._calibration: list[float] = []  # sorted raw train scores
        self.feature_names = list(FEATURE_NAMES)

    # ── To implement per model ──

    @abstractmethod
    def _build(self):
        """Return the sklearn estimator (scaler is added around it)."""

    def _raw_scores(self, X) -> list[float]:
        """Raw anomaly scores, higher = more anomalous. Default:
        -decision_function (works for IForest / LOF novelty / OC-SVM)."""
        return [-s for s in self._pipeline.decision_function(X)]

    # ── Common API ──

    def fit(self, X: list[list[float]]) -> "MLModel":
        _require_sklearn()
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler

        if len(X) < 20:
            raise ValueError(f"{self.name}: au moins 20 échantillons requis (reçu {len(X)})")
        self._pipeline = Pipeline([("scaler", StandardScaler()), ("model", self._build())])
        self._fit_pipeline(X)
        # Calibrate the empirical CDF on (a subsample of) the training scores.
        raw = self._raw_scores(X[:_CALIBRATION_MAX])
        self._calibration = sorted(raw)
        self.fitted = True
        logger.info("%s fitted on %d samples", self.name, len(X))
        return self

    def _fit_pipeline(self, X) -> None:
        self._pipeline.fit(X)

    def score(self, X: list[list[float]]) -> list[float]:
        """Normalized anomaly scores in [0,1] (empirical CDF vs training)."""
        if not self.fitted:
            raise RuntimeError(f"{self.name}: model not fitted")
        n = len(self._calibration)
        return [bisect.bisect_left(self._calibration, r) / n for r in self._raw_scores(X)]

    def score_one(self, x: list[float]) -> float:
        return self.score([x])[0]

    # ── Persistence ──

    def save(self, path: str) -> None:
        _require_sklearn()
        import joblib

        joblib.dump({
            "name": self.name,
            "pipeline": self._pipeline,
            "calibration": self._calibration,
            "feature_names": self.feature_names,
        }, path)

    def load(self, path: str) -> "MLModel":
        _require_sklearn()
        import joblib

        blob = joblib.load(path)
        if blob.get("feature_names") != list(FEATURE_NAMES):
            # The model was trained on another feature layout — scoring it on
            # today's vectors would be silently wrong. Refuse loudly.
            raise ValueError(
                f"{self.name}: feature mismatch — modèle entraîné sur "
                f"{blob.get('feature_names')}, features actuelles {list(FEATURE_NAMES)}. Ré-entraîner."
            )
        self._pipeline = blob["pipeline"]
        self._calibration = blob["calibration"]
        self.fitted = True
        return self


class MLDetectorRule(BaseMLDetector):
    """Adapter: any fitted MLModel becomes a rule in the V1 engine.

    Cooldowns, persistence, WebSocket publication, API and demo UI all apply
    without modification — this is the V1 'a detector IS a rule' hook made
    concrete.
    """

    category = "behavior"
    severity = Severity.MEDIUM

    def __init__(self, model: MLModel, extractor: FeatureExtractor, threshold: float = 0.97):
        self.model = model
        self.extractor = extractor
        self.threshold = threshold
        self.rule_id = f"ML_{model.name.upper()}"
        self.title = f"Anomalie ML ({model.name})"

    def score(self, state, event, metrics) -> float | None:
        if not self.model.fitted:
            return None  # cold start: the model abstains, rules keep guarding
        fv = self.extractor.extract(state, event, metrics)
        try:
            return self.model.score_one(fv.as_list())
        except Exception:
            logger.exception("%s scoring failed — abstaining", self.rule_id)
            return None
