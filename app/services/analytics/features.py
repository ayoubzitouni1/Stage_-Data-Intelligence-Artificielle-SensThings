"""Feature engineering — the single feature contract of the platform.

One FeatureVector is computed per telemetry event and consumed by EVERY
downstream component (ML models, behaviour profiles, risk scoring,
explanations, dataset export). Computing features in exactly one place kills
training/serving skew: the model always scores the same numbers it was
trained on.

Adding a feature = add the field + its entry in FEATURE_NAMES + its
computation in FeatureExtractor.extract(). Everything downstream (profiles,
z-scores, dataset columns, model inputs) picks it up automatically.
"""

import math
from datetime import datetime

from pydantic import BaseModel

from app.services.anomaly.events import TelemetryEvent, ZoneDef
from app.services.anomaly.geometry import point_in_polygon, zones_for_event
from app.services.anomaly.state import DeviceState, EventMetrics

# Ordered numeric feature names — the canonical column order for ML inputs
# and dataset exports. NEVER reorder (retrain instead); append only.
FEATURE_NAMES: list[str] = [
    "speed_mps",
    "accel_mps2",
    "turn_deg",
    "gap_s",
    "distance_m",
    "stillness_s",
    "battery_pct",
    "battery_delta",
    "temperature_c",
    "cpu_load",
    "healthy",
    "sdr_ok",
    "has_position",
    "in_authorized",
    "in_forbidden",
    "rolling_speed_mean",
    "rolling_speed_std",
    "speed_zscore",
    "hour_sin",
    "hour_cos",
]


class FeatureVector(BaseModel):
    """Numeric snapshot of one device event. None = feature not computable
    from this event (no position yet, first event, ...) — as_list() maps it
    to 0.0, with `has_position` / `gap_s` acting as explicit missing flags."""

    device_id: str
    timestamp: datetime

    # Motion
    speed_mps: float | None = None
    accel_mps2: float | None = None
    turn_deg: float | None = None
    gap_s: float | None = None
    distance_m: float | None = None
    stillness_s: float | None = None
    # Device health
    battery_pct: float | None = None
    battery_delta: float | None = None
    temperature_c: float | None = None
    cpu_load: float | None = None
    healthy: float = 1.0
    sdr_ok: float = 1.0
    # Spatial
    has_position: float = 0.0
    in_authorized: float | None = None  # None when no zones apply
    in_forbidden: float | None = None
    # Behaviour context
    rolling_speed_mean: float | None = None
    rolling_speed_std: float | None = None
    speed_zscore: float | None = None
    # Time-of-day (cyclic encoding — 23h and 0h are neighbours)
    hour_sin: float = 0.0
    hour_cos: float = 1.0

    def as_list(self) -> list[float]:
        """Values in FEATURE_NAMES order; None → 0.0."""
        return [float(getattr(self, name) or 0.0) for name in FEATURE_NAMES]

    def as_dict(self) -> dict[str, float | None]:
        return {name: getattr(self, name) for name in FEATURE_NAMES}


class FeatureExtractor:
    """Stateless mapper (DeviceState, TelemetryEvent, EventMetrics) → FeatureVector.

    All rolling values come from DeviceState — the extractor itself keeps no
    state, so it can be shared across devices and processes.
    """

    def __init__(self, zones: list[ZoneDef] | None = None):
        self.zones = list(zones or [])

    def set_zones(self, zones: list[ZoneDef]) -> None:
        self.zones = list(zones)

    def extract(
        self,
        state: DeviceState,
        event: TelemetryEvent,
        metrics: EventMetrics | None = None,
    ) -> FeatureVector:
        m = metrics or state.last_metrics or EventMetrics()

        # Acceleration: delta between the two most recent speed samples.
        accel = None
        if m.speed_mps is not None and m.dt_s and m.dt_s > 0 and len(state.speed_samples) >= 2:
            accel = (state.speed_samples[-1] - state.speed_samples[-2]) / m.dt_s

        # Stillness: time since the last movement proof.
        stillness = None
        if state.last_moved_at is not None:
            stillness = max(0.0, (event.timestamp - state.last_moved_at).total_seconds())

        # Battery delta vs the previous event.
        battery_delta = None
        prev = state.events[-2] if len(state.events) >= 2 else None
        if prev is not None and prev.mobile_battery_level is not None and event.mobile_battery_level is not None:
            battery_delta = float(event.mobile_battery_level - prev.mobile_battery_level)

        res = event.device_resources or {}
        temp = res.get("temperature_c")
        cpu = res.get("cpu_load_1m")

        # Zone membership (only when position + applicable zones exist).
        in_auth = in_forb = None
        if event.position is not None:
            applicable = zones_for_event(self.zones, event.org_unit_id)
            auth = [z for z in applicable if z.kind == "authorized"]
            forb = [z for z in applicable if z.kind == "forbidden"]
            if auth:
                in_auth = 1.0 if any(point_in_polygon(event.position, z.polygon) for z in auth) else 0.0
            if forb:
                in_forb = 1.0 if any(point_in_polygon(event.position, z.polygon) for z in forb) else 0.0

        # Rolling speed baseline (excluding the current sample — the z-score
        # must compare the new value against the PAST, not against itself).
        samples = list(state.speed_samples)[:-1] if m.speed_mps is not None else list(state.speed_samples)
        r_mean = r_std = z = None
        if len(samples) >= 2:
            r_mean = sum(samples) / len(samples)
            var = sum((s - r_mean) ** 2 for s in samples) / (len(samples) - 1)
            r_std = var**0.5
            if m.speed_mps is not None and r_std > 1e-6:
                z = (m.speed_mps - r_mean) / r_std

        hour = event.timestamp.hour + event.timestamp.minute / 60.0
        angle = 2 * math.pi * hour / 24.0

        return FeatureVector(
            device_id=event.device_id,
            timestamp=event.timestamp,
            speed_mps=m.speed_mps,
            accel_mps2=accel,
            turn_deg=m.turn_deg,
            gap_s=m.gap_s,
            distance_m=m.distance_m,
            stillness_s=stillness,
            battery_pct=float(event.mobile_battery_level) if event.mobile_battery_level is not None else None,
            battery_delta=battery_delta,
            temperature_c=float(temp) if isinstance(temp, (int, float)) else None,
            cpu_load=float(cpu) if isinstance(cpu, (int, float)) else None,
            healthy=1.0 if event.device_status == "ok" and event.app_status in ("ok", "unstable_internet") else 0.0,
            sdr_ok=1.0 if (event.sdr_status is None or event.sdr_status in ("ready", "ok")) else 0.0,
            has_position=1.0 if event.position is not None else 0.0,
            in_authorized=in_auth,
            in_forbidden=in_forb,
            rolling_speed_mean=r_mean,
            rolling_speed_std=r_std,
            speed_zscore=z,
            hour_sin=math.sin(angle),
            hour_cos=math.cos(angle),
        )
