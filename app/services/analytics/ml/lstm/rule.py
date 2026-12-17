"""LSTMTemporalDetector — the autoencoder plugged into the anomaly engine.

"A detector IS a rule" (anomaly/detectors.py): this class subclasses
BaseMLDetector, so cooldowns, persistence, WebSocket publication, API and
demo UI all apply unchanged. BaseMLDetector.on_event handles emission
(score + threshold in details); this class only implements score().

Design decisions:
  - The detector keeps its OWN per-device deque of feature rows instead of
    re-deriving windows from DeviceState.events: the window must contain
    exactly the FeatureVector rows the model was trained on, computed by the
    same FeatureExtractor at the moment each event arrived (rolling stats
    differ if recomputed later) — training/serving skew again.
  - Warm-up abstention: until a device has window_size rows buffered (or the
    predictor is not fitted), score() returns None and the deterministic
    rules keep guarding — same cold-start policy as MLDetectorRule.
  - Any scoring exception → abstain and log, never break the engine loop.
"""

import logging
from collections import deque

from app.services.analytics.features import FeatureExtractor
from app.services.analytics.ml.lstm.predictor import Predictor
from app.services.anomaly.detectors import BaseMLDetector
from app.services.anomaly.events import Severity, TelemetryEvent
from app.services.anomaly.state import DeviceState, EventMetrics

logger = logging.getLogger(__name__)


class LSTMTemporalDetector(BaseMLDetector):
    """Temporal anomaly detector: recent feature window vs learned normality."""

    rule_id = "ML_LSTM_TEMPORAL_ANOMALY"
    category = "behavior"
    severity = Severity.MEDIUM
    title = "Anomalie temporelle (LSTM)"

    def __init__(
        self,
        predictor: Predictor,
        extractor: FeatureExtractor,
        threshold: float | None = None,
    ):
        self.predictor = predictor
        self.extractor = extractor
        self.threshold = threshold if threshold is not None else predictor.config.threshold
        # device_id → deque of feature rows (bounded at window_size).
        self._buffers: dict[str, deque[list[float]]] = {}

    def _buffer(self, device_id: str) -> deque[list[float]]:
        buf = self._buffers.get(device_id)
        if buf is None:
            buf = deque(maxlen=self.predictor.config.window_size)
            self._buffers[device_id] = buf
        return buf

    def score(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics
    ) -> float | None:
        fv = self.extractor.extract(state, event, metrics)
        buf = self._buffer(event.device_id)
        buf.append(fv.as_list())
        if not self.predictor.fitted:
            return None  # cold start: the model abstains, rules keep guarding
        if len(buf) < self.predictor.config.window_size:
            return None  # warm-up: not enough history for one window yet
        try:
            return self.predictor.score_window(list(buf))
        except Exception:
            logger.exception("%s scoring failed — abstaining", self.rule_id)
            return None

    def reset_device(self, device_id: str) -> None:
        """Drop one device's window buffer (demo/tests parity with the engine)."""
        self._buffers.pop(device_id, None)


__all__ = ["LSTMTemporalDetector"]
