"""ML plug-in point for the anomaly engine.

Design principle: **an ML detector IS a rule.** Future models (Isolation
Forest, LSTM autoencoder, ...) subclass BaseMLDetector, implement score(),
and are added to the engine with engine.register_rule(detector). Everything
else (cooldowns, persistence, publication, API, demo UI) works unchanged.

Example (future):

    class IsolationForestDetector(BaseMLDetector):
        rule_id = "ML_ISOLATION_FOREST"
        title = "Comportement anormal (Isolation Forest)"
        threshold = 0.65

        def __init__(self, model_path: str):
            self._model = joblib.load(model_path)

        def score(self, state, event, metrics):
            features = [[metrics.speed_mps or 0, metrics.turn_deg or 0, ...]]
            return float(-self._model.score_samples(features)[0])

    engine.register_rule(IsolationForestDetector("models/iforest.joblib"))
"""

from abc import abstractmethod

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class BaseMLDetector(AnomalyRule):
    """Base class for ML-driven detectors.

    Subclasses implement score() returning an anomaly score (higher = more
    anomalous) or None when the model can't evaluate the event (missing
    features, cold start). A score >= threshold emits an anomaly.
    """

    rule_id = "ML_DETECTOR"
    category = "behavior"
    severity = Severity.MEDIUM
    title = "Anomalie détectée par modèle ML"
    threshold: float = 0.5

    @abstractmethod
    def score(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics
    ) -> float | None:
        """Anomaly score for this event; None = model abstains."""

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        s = self.score(state, event, metrics)
        if s is None or s < self.threshold:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Score d'anomalie {s:.3f} (seuil {self.threshold})",
            details={"score": round(s, 4), "threshold": self.threshold},
        )]
