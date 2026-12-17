"""Connectivity rules: device offline, signal loss, missing data fields."""

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class DeviceOfflineRule(AnomalyRule):
    """Device sent no telemetry for longer than offline_threshold_s (sweep)."""

    rule_id = "DEVICE_OFFLINE"
    category = "connectivity"
    severity = Severity.HIGH
    title = "Appareil hors ligne"

    def on_sweep(self, state: DeviceState, ctx: RuleContext) -> list[AnomalyEvent]:
        if state.last_seen is None or state.flagged_offline:
            return []
        silence_s = (ctx.now - state.last_seen).total_seconds()
        if silence_s < ctx.config.offline_threshold_s:
            return []
        state.flagged_offline = True  # emit once per offline period
        return [self.emit(
            state=state,
            ctx=ctx,
            message=f"Aucune télémétrie depuis {int(silence_s)}s (seuil {int(ctx.config.offline_threshold_s)}s)",
            details={"silence_s": round(silence_s, 1), "last_seen": state.last_seen.isoformat()},
        )]


class SignalLossRule(AnomalyRule):
    """Gap between two consecutive events exceeded signal_gap_s (device recovered after a silence)."""

    rule_id = "SIGNAL_LOSS"
    category = "connectivity"
    severity = Severity.MEDIUM
    title = "Perte de signal"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        if metrics.gap_s is None or metrics.gap_s < ctx.config.signal_gap_s:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Silence de {int(metrics.gap_s)}s entre deux télémétries (seuil {int(ctx.config.signal_gap_s)}s)",
            details={"gap_s": round(metrics.gap_s, 1)},
        )]


class MissingDataRule(AnomalyRule):
    """Expected telemetry fields are absent (battery, position, resources)."""

    rule_id = "MISSING_DATA"
    category = "connectivity"
    severity = Severity.LOW
    title = "Données manquantes"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        missing: list[str] = []
        if ctx.config.expect_battery and event.mobile_battery_level is None:
            missing.append("mobile_battery_level")
        if ctx.config.expect_position and event.position is None:
            missing.append("position")
        if ctx.config.expect_resources and event.device_resources is None:
            missing.append("device_resources")
        if not missing:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Champs attendus absents: {', '.join(missing)}",
            details={"missing_fields": missing},
        )]
