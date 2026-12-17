"""Zone rules: leaving authorized zones, entering forbidden zones.

Zones are polygons in room-plan coordinates (see ZoneDef). Rules only fire
when the event carries a position AND at least one applicable zone exists —
no zones configured means no zone anomalies (fail-open by design: zones are
opt-in per deployment).
"""

from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent
from app.services.anomaly.geometry import point_in_polygon, zones_for_event
from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.state import DeviceState, EventMetrics


class ZoneExitRule(AnomalyRule):
    """Device position is outside every authorized zone."""

    rule_id = "ZONE_EXIT"
    category = "zone"
    severity = Severity.HIGH
    title = "Sortie de zone autorisée"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        if event.position is None:
            return []
        authorized = [z for z in zones_for_event(ctx.zones, event.org_unit_id) if z.kind == "authorized"]
        if not authorized:
            return []
        if any(point_in_polygon(event.position, z.polygon) for z in authorized):
            return []
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Position ({event.position.x:.1f}, {event.position.y:.1f}) hors de toute zone autorisée",
            details={
                "position": {"x": event.position.x, "y": event.position.y},
                "authorized_zones": [z.name for z in authorized],
            },
        )]


class ForbiddenZoneRule(AnomalyRule):
    """Device position is inside a forbidden zone."""

    rule_id = "FORBIDDEN_ZONE"
    category = "zone"
    severity = Severity.CRITICAL
    title = "Entrée en zone interdite"

    def on_event(
        self, state: DeviceState, event: TelemetryEvent, metrics: EventMetrics, ctx: RuleContext
    ) -> list[AnomalyEvent]:
        if event.position is None:
            return []
        forbidden = [z for z in zones_for_event(ctx.zones, event.org_unit_id) if z.kind == "forbidden"]
        hits = [z for z in forbidden if point_in_polygon(event.position, z.polygon)]
        if not hits:
            return []
        zone = hits[0]
        return [self.emit(
            state=state,
            ctx=ctx,
            event=event,
            message=f"Position ({event.position.x:.1f}, {event.position.y:.1f}) dans la zone interdite « {zone.name} »",
            details={
                "position": {"x": event.position.x, "y": event.position.y},
                "zone_id": zone.id,
                "zone_name": zone.name,
            },
        )]
