"""Rule registry. build_default_rules() is the single source of truth for
which rules run — the worker, the API catalog and the demo all use it."""

from app.services.anomaly.rules.base import AnomalyRule, RuleContext
from app.services.anomaly.rules.behavior import UnusualBehaviorRule
from app.services.anomaly.rules.connectivity import (
    DeviceOfflineRule,
    MissingDataRule,
    SignalLossRule,
)
from app.services.anomaly.rules.data_quality import (
    DataInconsistencyRule,
    LowBatteryRule,
    SensorFaultRule,
)
from app.services.anomaly.rules.movement import (
    AbnormalSpeedRule,
    ImmobilityRule,
    PositionJumpRule,
    SharpTurnRule,
)
from app.services.anomaly.rules.zones import ForbiddenZoneRule, ZoneExitRule


def build_default_rules() -> list[AnomalyRule]:
    return [
        # Connectivity
        DeviceOfflineRule(),
        SignalLossRule(),
        MissingDataRule(),
        # Movement
        ImmobilityRule(),
        AbnormalSpeedRule(),
        PositionJumpRule(),
        SharpTurnRule(),
        # Zones
        ZoneExitRule(),
        ForbiddenZoneRule(),
        # Data quality
        SensorFaultRule(),
        DataInconsistencyRule(),
        LowBatteryRule(),
        # Behaviour
        UnusualBehaviorRule(),
    ]


__all__ = [
    "AnomalyRule",
    "RuleContext",
    "build_default_rules",
]
