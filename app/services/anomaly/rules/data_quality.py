"""Data-quality rules: sensor faults, incoherent telemetry, low battery."""

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class SensorFaultRule(AnomalyRule):
    """Device reports an unhealthy hardware/app/SDR status or overheating."""

    rule_id = "SENSOR_FAULT"
    category = "data_quality"
    severity = Severity.MEDIUM
    title = "Capteur défaillant"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        cfg = ctx.config
        faults: list[str] = []
        if event.device_status not in cfg.healthy_device_status:
            faults.append(f"device_status={event.device_status}")
        if event.app_status not in cfg.healthy_app_status:
            faults.append(f"app_status={event.app_status}")
        if event.sdr_status is not None and event.sdr_status not in cfg.healthy_sdr_status:
            faults.append(f"sdr_status={event.sdr_status}")
        temp = (event.device_resources or {}).get("temperature_c")
        if isinstance(temp, (int, float)) and temp > cfg.temperature_max_c:
            faults.append(f"temperature_c={temp}")
        if not faults:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message="État capteur anormal: " + ", ".join(faults),
            details={"faults": faults},
        )]


class DataInconsistencyRule(AnomalyRule):
    """Telemetry that contradicts physics or itself (clock drift, battery jump, out-of-order)."""

    rule_id = "DATA_INCONSISTENCY"
    category = "data_quality"
    severity = Severity.MEDIUM
    title = "Incohérence des données"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        cfg = ctx.config
        issues: list[str] = []

        # Timestamp in the future vs engine clock (device clock drift)
        ahead_s = (event.timestamp - ctx.now).total_seconds()
        if ahead_s > cfg.future_timestamp_tolerance_s:
            issues.append(f"timestamp {int(ahead_s)}s dans le futur")

        # Out-of-order event (negative dt)
        if metrics.dt_s is not None and metrics.dt_s < 0:
            issues.append(f"événement antérieur au précédent ({metrics.dt_s:.0f}s)")

        # Battery going UP significantly between samples (field device, no charger)
        prev = state.events[-2] if len(state.events) >= 2 else None
        if (
            prev is not None
            and prev.mobile_battery_level is not None
            and event.mobile_battery_level is not None
        ):
            jump = event.mobile_battery_level - prev.mobile_battery_level
            if jump > cfg.battery_jump_pct:
                issues.append(f"batterie +{jump}% entre deux échantillons")

        if not issues:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message="Télémétrie incohérente: " + "; ".join(issues),
            details={"issues": issues},
        )]


class LowBatteryRule(AnomalyRule):
    """Battery below the operational threshold — device will die mid-exam."""

    rule_id = "LOW_BATTERY"
    category = "data_quality"
    severity = Severity.LOW
    title = "Batterie faible"
    cooldown_s = 900  # don't nag every heartbeat while battery drains

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        lvl = event.mobile_battery_level
        if lvl is None or lvl >= ctx.config.low_battery_pct:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Batterie à {lvl}% (seuil {ctx.config.low_battery_pct}%)",
            details={"battery_pct": lvl},
        )]
