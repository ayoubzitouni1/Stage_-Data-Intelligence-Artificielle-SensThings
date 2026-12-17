"""Movement rules: immobility, abnormal speed, position jumps, sharp turns.

Speed/turn rules need continuous position data (event.position). Until the
firmware sends it, they simply never fire — the immobility rule falls back to
the firmware `mobile` flag, which today's heartbeats already carry.
"""

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class ImmobilityRule(AnomalyRule):
    """No proof of movement for longer than immobility_threshold_s (sweep).

    A verificator is supposed to patrol classrooms — a device that stays
    perfectly still for 15+ minutes during an exam is suspicious (device left
    in a bag, verificator not doing rounds).
    """

    rule_id = "ABNORMAL_IMMOBILITY"
    category = "movement"
    severity = Severity.MEDIUM
    title = "Immobilité anormale"

    def on_sweep(self, state: DeviceState, ctx: RuleContext) -> list[AnomalyEvent]:
        # Only meaningful while the device is alive (offline handled elsewhere)
        if state.last_seen is None or state.flagged_immobile or state.flagged_offline:
            return []
        if (ctx.now - state.last_seen).total_seconds() >= ctx.config.offline_threshold_s:
            return []
        if state.last_moved_at is None:
            return []
        still_s = (ctx.now - state.last_moved_at).total_seconds()
        if still_s < ctx.config.immobility_threshold_s:
            return []
        state.flagged_immobile = True  # emit once per immobility period
        return [self.emit(
            state=state,
            ctx=ctx,
            message=f"Aucun mouvement depuis {int(still_s // 60)} min (seuil {int(ctx.config.immobility_threshold_s // 60)} min)",
            details={"still_s": round(still_s, 1), "last_moved_at": state.last_moved_at.isoformat()},
        )]


class AbnormalSpeedRule(AnomalyRule):
    """Displacement speed above max_speed_mps (running / device thrown / vehicle)."""

    rule_id = "ABNORMAL_SPEED"
    category = "movement"
    severity = Severity.HIGH
    title = "Vitesse anormale"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        v = metrics.speed_mps
        # Above teleport speed it's a data problem, not a movement one → PositionJumpRule
        if v is None or v <= ctx.config.max_speed_mps or v > ctx.config.teleport_speed_mps:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Vitesse de {v:.1f} m/s (seuil {ctx.config.max_speed_mps} m/s)",
            details={"speed_mps": round(v, 2), "distance_m": round(metrics.distance_m or 0, 2)},
        )]


class PositionJumpRule(AnomalyRule):
    """Physically impossible displacement (teleport) → position data inconsistency."""

    rule_id = "POSITION_JUMP"
    category = "data_quality"
    severity = Severity.MEDIUM
    title = "Incohérence de position"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        v = metrics.speed_mps
        if v is None or v <= ctx.config.teleport_speed_mps:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Saut de position impossible: {metrics.distance_m:.1f} m en {metrics.dt_s:.1f}s ({v:.1f} m/s)",
            details={"speed_mps": round(v, 2), "distance_m": round(metrics.distance_m or 0, 2)},
        )]


class SharpTurnRule(AnomalyRule):
    """Sudden trajectory change (heading shift above sharp_turn_deg while moving)."""

    rule_id = "SHARP_TURN"
    category = "movement"
    severity = Severity.LOW
    title = "Changement brutal de trajectoire"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        if metrics.turn_deg is None or metrics.speed_mps is None:
            return []
        if metrics.speed_mps < ctx.config.sharp_turn_min_speed_mps:
            return []
        if metrics.turn_deg < ctx.config.sharp_turn_deg:
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Virage de {metrics.turn_deg:.0f}° à {metrics.speed_mps:.1f} m/s",
            details={"turn_deg": round(metrics.turn_deg, 1), "speed_mps": round(metrics.speed_mps, 2)},
        )]
