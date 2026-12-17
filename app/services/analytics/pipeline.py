"""AnalyticsPipeline — orchestrates the full V2 flow for each event.

    TelemetryEvent
        │
        ▼
    AnomalyEngine (V1 rules + registered ML detector rules)
        │ anomalies, DeviceState (metrics)
        ▼
    FeatureExtractor → FeatureVector          (single feature contract)
        ├─► BehaviorProfile (deviations THEN update — compare to the past)
        ├─► TrajectoryBuilder / TimelineBuilder
        ├─► ML models scoring (for the risk fusion)
        ├─► RiskScorer → RiskBreakdown (0-100, risk-level transitions)
        ├─► Explainer → one Explanation per anomaly
        └─► DatasetBuilder (feature row + weak rule labels)

The pipeline is pure compute like the engine: callers (worker, demo, tests)
handle persistence and publication. ML models are optional — with none
registered, everything else works identically (rules + profiles + risk).
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from app.services.analytics.dataset import DatasetBuilder
from app.services.analytics.explain import Explainer, Explanation
from app.services.analytics.features import FeatureExtractor, FeatureVector
from app.services.analytics.profile import ProfileStore
from app.services.analytics.risk import RiskBreakdown, RiskScorer
from app.services.analytics.timeline import TimelineBuilder
from app.services.analytics.trajectory import TrajectoryBuilder
from app.services.anomaly import AnomalyEngine
from app.services.anomaly.events import AnomalyEvent, TelemetryEvent, ZoneDef

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    event: TelemetryEvent
    anomalies: list[AnomalyEvent]
    explanations: list[Explanation]
    features: FeatureVector
    risk: RiskBreakdown
    risk_level_changed: bool = False


@dataclass
class SweepResult:
    anomalies: list[AnomalyEvent] = field(default_factory=list)
    explanations: list[Explanation] = field(default_factory=list)
    risks: dict = field(default_factory=dict)  # device_id → RiskBreakdown


class AnalyticsPipeline:
    def __init__(
        self,
        engine: AnomalyEngine | None = None,
        zones: list[ZoneDef] | None = None,
        ml_models: list | None = None,          # list[MLModel] (optional)
        ml_threshold: float = 0.97,
        dataset_enabled: bool = True,
    ):
        self.engine = engine or AnomalyEngine(zones=zones)
        if zones is not None:
            self.engine.set_zones(zones)
        self.extractor = FeatureExtractor(zones=self.engine.zones)
        self.trajectory = TrajectoryBuilder()
        self.timeline = TimelineBuilder()
        self.profiles = ProfileStore()
        self.risk = RiskScorer()
        self.explainer = Explainer()
        self.dataset = DatasetBuilder() if dataset_enabled else None
        self.ml_models = list(ml_models or [])

        # ML detectors join the engine as rules: cooldowns, feed, API and demo
        # apply to them with zero extra plumbing.
        if self.ml_models:
            from app.services.analytics.ml.base import MLDetectorRule

            for model in self.ml_models:
                self.engine.register_rule(MLDetectorRule(model, self.extractor, threshold=ml_threshold))

    def set_zones(self, zones: list[ZoneDef]) -> None:
        self.engine.set_zones(zones)
        self.extractor.set_zones(zones)

    # ── Event path ──

    def process_event(self, event: TelemetryEvent) -> PipelineResult:
        anomalies = self.engine.process_event(event)
        state = self.engine.store.get_or_create(event.device_id)
        metrics = state.last_metrics
        fv = self.extractor.extract(state, event, metrics)

        # Profile: measure deviation against the PAST, then absorb the event.
        profile = self.profiles.get_or_create(event.device_id)
        deviations = profile.deviations(fv) if profile.is_mature() else []
        profile.update(fv)

        # Movement history + timeline.
        self.trajectory.add_event(event, metrics.speed_mps if metrics else None)
        self.timeline.add_telemetry(event)
        for a in anomalies:
            self.timeline.add_anomaly(a)

        # ML scores for the risk fusion (best-effort — a broken model must
        # never take the pipeline down).
        ml_scores: dict[str, float] = {}
        for model in self.ml_models:
            if not getattr(model, "fitted", False):
                continue
            try:
                ml_scores[model.name] = model.score_one(fv.as_list())
            except Exception:
                logger.exception("ML model %s scoring failed (ignored)", model.name)

        # Risk.
        self.risk.add_anomalies(anomalies)
        self.risk.set_ml_scores(event.device_id, ml_scores)
        self.risk.set_deviations(event.device_id, deviations)
        previous = self.risk.last(event.device_id)
        breakdown = self.risk.compute(event.device_id, event.timestamp)
        level_changed = previous is not None and previous.level != breakdown.level
        if level_changed:
            self.timeline.add_risk_change(
                event.device_id, event.timestamp, previous.level, breakdown.level, breakdown.risk,
            )

        # Explanations + dataset row.
        explanations = [self.explainer.explain(a, fv, profile) for a in anomalies]
        if self.dataset is not None:
            self.dataset.add(
                fv,
                client_id=event.client_id,
                org_unit_id=event.org_unit_id,
                anomaly_rules=[a.rule_id for a in anomalies],
                severities=[a.severity.value for a in anomalies],
            )

        return PipelineResult(
            event=event,
            anomalies=anomalies,
            explanations=explanations,
            features=fv,
            risk=breakdown,
            risk_level_changed=level_changed,
        )

    # ── Sweep path (absence-based rules) ──

    def sweep(self, now: datetime | None = None, device_ids: list[str] | None = None) -> SweepResult:
        anomalies = self.engine.sweep(now=now, device_ids=device_ids)
        result = SweepResult(anomalies=anomalies)

        self.risk.add_anomalies(anomalies)
        affected = {a.device_id for a in anomalies}
        for a in anomalies:
            self.timeline.add_anomaly(a)
            profile = self.profiles.get(a.device_id)
            result.explanations.append(self.explainer.explain(a, None, profile))
        for device_id in affected:
            previous = self.risk.last(device_id)
            breakdown = self.risk.compute(device_id, now or datetime.utcnow())
            if previous is not None and previous.level != breakdown.level:
                self.timeline.add_risk_change(device_id, breakdown.at, previous.level, breakdown.level, breakdown.risk)
            result.risks[device_id] = breakdown
        return result

    # ── Housekeeping ──

    def reset_device(self, device_id: str) -> None:
        self.engine.reset_device(device_id)
        self.trajectory.remove(device_id)
        self.timeline.remove(device_id)
        self.profiles.remove(device_id)
        self.risk.remove(device_id)

    def reset(self) -> None:
        self.engine.reset()
        self.trajectory.clear()
        self.timeline.clear()
        self.profiles.clear()
        self.risk.clear()
        if self.dataset is not None:
            self.dataset.clear()
