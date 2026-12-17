"""AnomalyEngine — the orchestrator.

Synchronous, pure-compute core (no I/O): callers feed TelemetryEvents and get
AnomalyEvents back. Persistence (Mongo/in-memory) and publication (Redis) are
the caller's job — see workers/anomaly_engine.py and app/demo/.

Responsibilities:
  - per-device state management (DeviceStateStore)
  - running every rule's on_event / on_sweep hooks
  - per-(device, rule) cooldown suppression to avoid alert spam
"""

import logging
from datetime import datetime, timezone

from app.services.anomaly.config import AnomalyEngineConfig
from app.services.anomaly.events import AnomalyEvent, TelemetryEvent, ZoneDef
from app.services.anomaly.rules import AnomalyRule, RuleContext, build_default_rules
from app.services.anomaly.state import DeviceStateStore

logger = logging.getLogger(__name__)


def _utcnow_naive() -> datetime:
    """Naive UTC now — matches how the platform stores datetimes in Mongo."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AnomalyEngine:
    def __init__(
        self,
        config: AnomalyEngineConfig | None = None,
        rules: list[AnomalyRule] | None = None,
        zones: list[ZoneDef] | None = None,
    ):
        self.config = config or AnomalyEngineConfig()
        self.rules = rules if rules is not None else build_default_rules()
        self.zones: list[ZoneDef] = list(zones or [])
        self.store = DeviceStateStore(self.config)

    # ── Configuration ──

    def set_zones(self, zones: list[ZoneDef]) -> None:
        self.zones = list(zones)

    def register_rule(self, rule: AnomalyRule) -> None:
        """Add a rule (or a future ML detector — detectors ARE rules)."""
        self.rules.append(rule)

    def rules_catalog(self) -> list[dict]:
        return [r.describe() for r in self.rules]

    # ── Processing ──

    def process_event(self, event: TelemetryEvent) -> list[AnomalyEvent]:
        """Feed one telemetry event through every on_event rule."""
        state = self.store.get_or_create(event.device_id)
        metrics = state.add_event(event, self.config)
        # Rule clock = event time, so replayed/simulated streams evaluate
        # consistently regardless of wall-clock.
        ctx = RuleContext(config=self.config, zones=self.zones, now=event.timestamp)

        anomalies: list[AnomalyEvent] = []
        for rule in self.rules:
            try:
                for anomaly in rule.on_event(state, event, metrics, ctx):
                    if self._passes_cooldown(state, rule, ctx.now):
                        anomalies.append(anomaly)
            except Exception:
                # One broken rule must never take down the whole engine.
                logger.exception("Rule %s failed on_event for device %s", rule.rule_id, event.device_id)
        return anomalies

    def sweep(self, now: datetime | None = None, device_ids: list[str] | None = None) -> list[AnomalyEvent]:
        """Run absence-based rules (offline, immobility) across device states.

        `now` is injectable for tests/simulations. `device_ids` restricts the
        sweep (used by the demo to keep scenarios isolated); None = all devices.
        """
        now = now or _utcnow_naive()
        ctx = RuleContext(config=self.config, zones=self.zones, now=now)

        anomalies: list[AnomalyEvent] = []
        for state in self.store.all_states():
            if device_ids is not None and state.device_id not in device_ids:
                continue
            for rule in self.rules:
                try:
                    for anomaly in rule.on_sweep(state, ctx):
                        if self._passes_cooldown(state, rule, now):
                            anomalies.append(anomaly)
                except Exception:
                    logger.exception("Rule %s failed on_sweep for device %s", rule.rule_id, state.device_id)
        return anomalies

    def reset(self) -> None:
        """Drop all device state (demo/tests)."""
        self.store.clear()

    def reset_device(self, device_id: str) -> None:
        """Drop one device's state — fresh windows, flags and cooldowns."""
        self.store.remove(device_id)

    # ── Internals ──

    def _passes_cooldown(self, state, rule: AnomalyRule, now: datetime) -> bool:
        cooldown = rule.cooldown_s if rule.cooldown_s is not None else self.config.default_cooldown_s
        last = state.cooldowns.get(rule.rule_id)
        if last is not None and (now - last).total_seconds() < cooldown:
            return False
        state.cooldowns[rule.rule_id] = now
        return True
