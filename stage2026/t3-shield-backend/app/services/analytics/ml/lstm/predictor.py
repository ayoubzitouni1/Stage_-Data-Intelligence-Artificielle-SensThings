"""Predictor — window in, calibrated [0,1] anomaly score out.

Mirrors the ml/base.py MLModel scoring contract exactly so the RiskScorer
and MLOps tooling treat the LSTM like every other model:

  - raw signal: per-window reconstruction MSE (higher = more anomalous);
  - normalisation: empirical CDF against the sorted training errors —
    a score of 0.97 reads "reconstructs worse than 97 % of the normal
    training windows", comparable across model families;
  - a Predictor refuses to score until fitted (RuntimeError), while the
    detector rule turns that refusal into a polite abstention.

A Predictor is a frozen inference bundle (model weights + normalizer state +
calibration + config); it is produced by the Trainer or persistence.load()
and never mutates.
"""

import bisect
from collections.abc import Sequence

from app.services.analytics.features import FEATURE_NAMES, FeatureVector
from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.model import LSTMAutoencoder
from app.services.analytics.ml.lstm.windows import MinMaxNormalizer, Window, _coerce_row


class Predictor:
    """Scores windows of feature rows against the trained normal envelope."""

    name = "lstm_autoencoder"

    def __init__(
        self,
        config: LSTMConfig | None = None,
        model: LSTMAutoencoder | None = None,
        normalizer: MinMaxNormalizer | None = None,
        calibration: Sequence[float] | None = None,
        feature_names: Sequence[str] | None = None,
    ):
        self.config = config or LSTMConfig()
        self.model = model
        self.normalizer = normalizer
        self.calibration: list[float] = sorted(float(c) for c in (calibration or []))
        self.feature_names = list(feature_names or FEATURE_NAMES)

    @property
    def fitted(self) -> bool:
        return (
            self.model is not None
            and self.normalizer is not None
            and self.normalizer.fitted
            and len(self.calibration) > 0
        )

    # ── Scoring ──

    def _prepare(self, rows: Sequence[FeatureVector | Sequence[float]]) -> Window:
        if not self.fitted:
            raise RuntimeError(f"{self.name}: predictor non entraîné — fit ou load requis")
        window = [_coerce_row(r) for r in rows]
        if len(window) != self.config.window_size:
            raise ValueError(
                f"{self.name}: fenêtre de {len(window)} lignes, "
                f"attendu window_size={self.config.window_size}"
            )
        assert self.normalizer is not None
        return self.normalizer.transform(window)

    def raw_error(self, rows: Sequence[FeatureVector | Sequence[float]]) -> float:
        """Reconstruction MSE of one window (training-normalised space)."""
        normalized = self._prepare(rows)
        assert self.model is not None
        return float(self.model.errors([normalized])[0])

    def score_window(self, rows: Sequence[FeatureVector | Sequence[float]]) -> float:
        """[0,1] anomaly score: empirical CDF of the raw error vs training."""
        err = self.raw_error(rows)
        return bisect.bisect_left(self.calibration, err) / len(self.calibration)


__all__ = ["Predictor"]
