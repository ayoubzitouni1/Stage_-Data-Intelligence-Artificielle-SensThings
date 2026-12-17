"""Behavioural rules: deviation from the device's OWN learned baseline.

This is the statistical (non-ML) tier of behaviour detection: a per-device
rolling z-score. It demonstrates the pattern future ML models will follow —
see detectors.BaseMLDetector for the ML plug-in point.
"""

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class UnusualBehaviorRule(AnomalyRule):
    """Current speed deviates strongly (z-score) from this device's own history."""

    rule_id = "UNUSUAL_BEHAVIOR"
    category = "behavior"
    severity = Severity.MEDIUM
    title = "Comportement inhabituel"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        v = metrics.speed_mps
        if v is None:
            return []
        # Need enough history for the baseline to mean something. NB: the
        # current sample was already appended by state.add_event, so require
        # min_samples + 1 and exclude it from the baseline.
        samples = list(state.speed_samples)[:-1]
        if len(samples) < ctx.config.baseline_min_samples:
            return []
        mean = sum(samples) / len(samples)
        var = sum((s - mean) ** 2 for s in samples) / (len(samples) - 1)
        std = var**0.5
        if std < 1e-6:
            return []
        z = (v - mean) / std
        if abs(z) < ctx.config.baseline_z_threshold:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=(
                f"Vitesse {v:.2f} m/s inhabituelle pour cet appareil "
                f"(baseline {mean:.2f}±{std:.2f} m/s, z={z:.1f})"
            ),
            details={
                "speed_mps": round(v, 2),
                "baseline_mean": round(mean, 3),
                "baseline_std": round(std, 3),
                "z_score": round(z, 2),
                "samples": len(samples),
            },
        )]
