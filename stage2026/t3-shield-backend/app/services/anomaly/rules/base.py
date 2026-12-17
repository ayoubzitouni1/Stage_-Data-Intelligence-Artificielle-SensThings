"""Rule contract. Every anomaly type is one AnomalyRule subclass.

Two hooks:
  on_event(state, event, metrics, ctx) — evaluated for every telemetry event
  on_sweep(state, ctx)                 — evaluated periodically (absence-based
                                         anomalies: offline, immobility, ...)

A rule returns a list of AnomalyEvent (usually 0 or 1). The engine applies
per-(device, rule) cooldowns afterwards, so rules stay stateless where possible.
"""

from abc import ABC
from dataclasses import dataclass
from datetime import datetime

from app.services.anomaly.config import AnomalyEngineConfig
from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent, ZoneDef
from app.services.anomaly.state import DeviceState, EventMetrics


@dataclass
class RuleContext:
    config: AnomalyEngineConfig
    zones: list[ZoneDef]
    now: datetime


class AnomalyRule(ABC):
    rule_id: str = "BASE"
    category: str = "generic"
    severity: Severity = Severity.MEDIUM
    title: str = "Anomaly"
    # None → engine uses config.default_cooldown_s
    cooldown_s: float | None = None

    def on_event(
        self,
        state: DeviceState,
        event: TelemetryEvent,
        metrics: EventMetrics,
        ctx: RuleContext,
    ) -> list[AnomalyEvent]:
        return []

    def on_sweep(self, state: DeviceState, ctx: RuleContext) -> list[AnomalyEvent]:
        return []

    # ── Helper ──

    def emit(
        self,
        *,
        state: DeviceState,
        ctx: RuleContext,
        message: str,
        event: TelemetryEvent | None = None,
        severity: Severity | None = None,
        details: dict | None = None,
    ) -> AnomalyEvent:
        src = event or state.last_event
        return AnomalyEvent(
            client_id=src.client_id if src else "",
            device_id=state.device_id,
            org_unit_id=src.org_unit_id if src else None,
            rule_id=self.rule_id,
            category=self.category,
            severity=severity or self.severity,
            title=self.title,
            message=message,
            detected_at=ctx.now,
            event_timestamp=event.timestamp if event else (src.timestamp if src else None),
            details=details or {},
        )

    def describe(self) -> dict:
        """Catalog entry (API /anomalies/rules + demo UI)."""
        return {
            "rule_id": self.rule_id,
            "category": self.category,
            "severity": self.severity.value,
            "title": self.title,
            "description": (self.__doc__ or "").strip().split("\n")[0],
        }
