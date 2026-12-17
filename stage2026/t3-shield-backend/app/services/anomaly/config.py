"""Engine thresholds. One flat config object, overridable per deployment.

Defaults are aligned with the existing platform behaviour where one exists
(offline_threshold_s mirrors device_monitor.HEARTBEAT_THRESHOLD_SECONDS).
All durations in seconds, distances in meters, speeds in m/s.
"""

from pydantic import BaseModel, Field


class AnomalyEngineConfig(BaseModel):
    # ── Connectivity ──
    offline_threshold_s: float = Field(default=360, description="No telemetry for this long → DEVICE_OFFLINE (matches device_monitor)")
    signal_gap_s: float = Field(default=180, description="Gap between two consecutive events → SIGNAL_LOSS (device recovered after silence)")

    # ── Movement ──
    immobility_threshold_s: float = Field(default=900, description="No movement for this long → ABNORMAL_IMMOBILITY")
    immobility_epsilon_m: float = Field(default=0.5, description="Position delta below this = 'did not move'")
    max_speed_mps: float = Field(default=3.0, description="Speed above this → ABNORMAL_SPEED (fast indoor run ≈ 3 m/s)")
    teleport_speed_mps: float = Field(default=10.0, description="Speed above this is physically impossible → POSITION_JUMP (data inconsistency)")
    sharp_turn_deg: float = Field(default=100.0, description="Heading change above this → SHARP_TURN")
    sharp_turn_min_speed_mps: float = Field(default=0.5, description="Ignore heading changes below this speed (noise while standing)")
    min_dt_s: float = Field(default=0.5, description="Ignore speed/turn computations over intervals shorter than this (noise)")

    # ── Data quality ──
    low_battery_pct: int = Field(default=15, description="Battery below this → LOW_BATTERY")
    battery_jump_pct: int = Field(default=20, description="Battery increase above this between samples (not charging) → DATA_INCONSISTENCY")
    temperature_max_c: float = Field(default=80.0, description="device_resources.temperature_c above this → SENSOR_FAULT")
    future_timestamp_tolerance_s: float = Field(default=30.0, description="Event timestamp ahead of engine clock beyond this → DATA_INCONSISTENCY")
    expect_position: bool = Field(default=False, description="True once firmware sends continuous position — missing position becomes MISSING_DATA")
    expect_battery: bool = Field(default=True, description="Missing battery level → MISSING_DATA")
    expect_resources: bool = Field(default=False, description="Missing device_resources → MISSING_DATA")

    # ── Behaviour baseline (statistical, per device) ──
    baseline_min_samples: int = Field(default=20, description="Minimum speed samples before the per-device baseline is trusted")
    baseline_z_threshold: float = Field(default=3.0, description="Speed z-score above this vs the device's own baseline → UNUSUAL_BEHAVIOR")
    baseline_window: int = Field(default=200, description="Rolling window size for the per-device speed baseline")

    # ── Engine ──
    default_cooldown_s: float = Field(default=120, description="Min seconds between two emissions of the same rule for the same device")
    state_window_size: int = Field(default=500, description="Max telemetry events kept in memory per device")

    # App/device status values considered healthy (mirrors ONLINE_HEARTBEAT_MATCH
    # semantics in services/cache.py: device 'ok' + app 'ok'/'unstable_internet').
    healthy_device_status: tuple[str, ...] = ("ok",)
    healthy_app_status: tuple[str, ...] = ("ok", "unstable_internet")
    healthy_sdr_status: tuple[str, ...] = ("ready", "ok")
