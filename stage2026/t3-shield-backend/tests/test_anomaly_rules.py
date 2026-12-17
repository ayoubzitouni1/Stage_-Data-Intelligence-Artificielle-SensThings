"""Rule-level tests: each anomaly family triggered by a crafted event stream.

Everything runs against the pure engine — no MongoDB, no Redis.
"""

from datetime import datetime, timedelta

from app.services.anomaly import (
    AnomalyEngine,
    AnomalyEngineConfig,
    Position,
    TelemetryEvent,
    ZoneDef,
)

T0 = datetime(2026, 7, 15, 9, 0, 0)


def make_engine(**config_overrides) -> AnomalyEngine:
    return AnomalyEngine(config=AnomalyEngineConfig(**config_overrides))


def ev(device="D1", t=T0, x=None, y=None, **kw) -> TelemetryEvent:
    pos = Position(x=x, y=y) if x is not None else None
    defaults = dict(mobile_battery_level=80, device_status="ok", app_status="ok", sdr_status="ready")
    defaults.update(kw)
    return TelemetryEvent(device_id=device, timestamp=t, position=pos, **defaults)


def rule_ids(anomalies) -> set[str]:
    return {a.rule_id for a in anomalies}


# ── Connectivity ─────────────────────────────────────────────────────────────


def test_device_offline_fires_once_then_resets():
    e = make_engine()
    e.process_event(ev(t=T0))
    # Silence beyond threshold → fires
    out1 = e.sweep(now=T0 + timedelta(seconds=400))
    assert "DEVICE_OFFLINE" in rule_ids(out1)
    # Second sweep while still offline → does NOT re-fire (flagged)
    out2 = e.sweep(now=T0 + timedelta(seconds=800))
    assert "DEVICE_OFFLINE" not in rule_ids(out2)
    # Device comes back, then goes silent again → fires again
    e.process_event(ev(t=T0 + timedelta(seconds=900)))
    out3 = e.sweep(now=T0 + timedelta(seconds=1400))
    assert "DEVICE_OFFLINE" in rule_ids(out3)


def test_signal_loss_on_gap():
    e = make_engine()
    e.process_event(ev(t=T0))
    out = e.process_event(ev(t=T0 + timedelta(seconds=240)))
    assert "SIGNAL_LOSS" in rule_ids(out)


def test_no_signal_loss_on_normal_cadence():
    e = make_engine()
    e.process_event(ev(t=T0))
    out = e.process_event(ev(t=T0 + timedelta(seconds=60)))
    assert "SIGNAL_LOSS" not in rule_ids(out)


def test_missing_data():
    e = make_engine(expect_position=True)
    out = e.process_event(ev(t=T0, mobile_battery_level=None))
    assert "MISSING_DATA" in rule_ids(out)


# ── Movement ─────────────────────────────────────────────────────────────────


def test_immobility_via_position():
    e = make_engine()
    for i in range(17):
        e.process_event(ev(t=T0 + timedelta(minutes=i), x=5.0, y=5.0))
    out = e.sweep(now=T0 + timedelta(minutes=16, seconds=30))
    assert "ABNORMAL_IMMOBILITY" in rule_ids(out)


def test_immobility_via_firmware_flag():
    """No position at all (today's heartbeats) — falls back to mobile=False."""
    e = make_engine()
    for i in range(17):
        e.process_event(ev(t=T0 + timedelta(minutes=i), mobile=False))
    out = e.sweep(now=T0 + timedelta(minutes=16, seconds=30))
    assert "ABNORMAL_IMMOBILITY" in rule_ids(out)


def test_no_immobility_when_moving():
    e = make_engine()
    for i in range(17):
        e.process_event(ev(t=T0 + timedelta(minutes=i), x=float(i), y=5.0))
    out = e.sweep(now=T0 + timedelta(minutes=16, seconds=30))
    assert "ABNORMAL_IMMOBILITY" not in rule_ids(out)


def test_abnormal_speed():
    e = make_engine()
    e.process_event(ev(t=T0, x=0.0, y=0.0))
    out = e.process_event(ev(t=T0 + timedelta(seconds=10), x=50.0, y=0.0))  # 5 m/s
    assert "ABNORMAL_SPEED" in rule_ids(out)
    assert "POSITION_JUMP" not in rule_ids(out)


def test_position_jump_not_speed():
    e = make_engine()
    e.process_event(ev(t=T0, x=0.0, y=0.0))
    out = e.process_event(ev(t=T0 + timedelta(seconds=1), x=50.0, y=0.0))  # 50 m/s
    assert "POSITION_JUMP" in rule_ids(out)
    assert "ABNORMAL_SPEED" not in rule_ids(out)


def test_sharp_turn():
    e = make_engine()
    e.process_event(ev(t=T0, x=0.0, y=0.0))
    e.process_event(ev(t=T0 + timedelta(seconds=10), x=10.0, y=0.0))   # east 1 m/s
    out = e.process_event(ev(t=T0 + timedelta(seconds=20), x=0.0, y=0.0))  # reversal
    assert "SHARP_TURN" in rule_ids(out)


# ── Zones ────────────────────────────────────────────────────────────────────

AUTH = ZoneDef(name="salle", kind="authorized", polygon=[(0, 0), (10, 0), (10, 10), (0, 10)])
FORBID = ZoneDef(name="archives", kind="forbidden", polygon=[(20, 0), (30, 0), (30, 10), (20, 10)])


def test_zone_exit():
    e = AnomalyEngine(config=AnomalyEngineConfig(), zones=[AUTH, FORBID])
    out = e.process_event(ev(t=T0, x=15.0, y=5.0))  # outside AUTH, not in FORBID
    assert "ZONE_EXIT" in rule_ids(out)
    assert "FORBIDDEN_ZONE" not in rule_ids(out)


def test_forbidden_zone():
    e = AnomalyEngine(config=AnomalyEngineConfig(), zones=[AUTH, FORBID])
    out = e.process_event(ev(t=T0, x=25.0, y=5.0))
    assert "FORBIDDEN_ZONE" in rule_ids(out)


def test_inside_authorized_is_clean():
    e = AnomalyEngine(config=AnomalyEngineConfig(), zones=[AUTH, FORBID])
    out = e.process_event(ev(t=T0, x=5.0, y=5.0))
    assert rule_ids(out) == set()


def test_no_zones_configured_no_zone_anomalies():
    e = make_engine()
    out = e.process_event(ev(t=T0, x=999.0, y=999.0))
    assert "ZONE_EXIT" not in rule_ids(out)


def test_org_unit_scoped_zone():
    scoped = ZoneDef(name="s", kind="authorized", polygon=[(0, 0), (10, 0), (10, 10), (0, 10)], org_unit_id="OU-A")
    e = AnomalyEngine(config=AnomalyEngineConfig(), zones=[scoped])
    # Device of another org_unit → the zone doesn't apply → no ZONE_EXIT
    out = e.process_event(ev(t=T0, x=50.0, y=50.0, org_unit_id="OU-B"))
    assert "ZONE_EXIT" not in rule_ids(out)
    # Device of OU-A outside → fires
    out = e.process_event(ev(device="D2", t=T0, x=50.0, y=50.0, org_unit_id="OU-A"))
    assert "ZONE_EXIT" in rule_ids(out)


# ── Data quality ─────────────────────────────────────────────────────────────


def test_sensor_fault():
    e = make_engine()
    out = e.process_event(ev(t=T0, device_status="antenna disconnected", sdr_status="usb_errors"))
    assert "SENSOR_FAULT" in rule_ids(out)


def test_overheating_is_sensor_fault():
    e = make_engine()
    out = e.process_event(ev(t=T0, device_resources={"temperature_c": 95.0}))
    assert "SENSOR_FAULT" in rule_ids(out)


def test_low_battery():
    e = make_engine()
    out = e.process_event(ev(t=T0, mobile_battery_level=10))
    assert "LOW_BATTERY" in rule_ids(out)


def test_battery_jump_inconsistency():
    e = make_engine()
    e.process_event(ev(t=T0, mobile_battery_level=40))
    out = e.process_event(ev(t=T0 + timedelta(seconds=60), mobile_battery_level=90))
    assert "DATA_INCONSISTENCY" in rule_ids(out)


# ── Behaviour baseline ───────────────────────────────────────────────────────


def test_unusual_behavior_z_score():
    e = make_engine()
    # 25 legs at a steady ~1 m/s (tiny jitter so std > 0)
    x = 0.0
    for i in range(25):
        x += 10.0 + (0.05 if i % 2 else -0.05)
        e.process_event(ev(t=T0 + timedelta(seconds=10 * (i + 1)), x=x, y=0.0))
    # A 2.5 m/s burst: below ABNORMAL_SPEED (3 m/s) but way off baseline
    out = e.process_event(ev(t=T0 + timedelta(seconds=260), x=x + 25.0, y=0.0))
    assert "UNUSUAL_BEHAVIOR" in rule_ids(out)
    assert "ABNORMAL_SPEED" not in rule_ids(out)


# ── Engine mechanics ─────────────────────────────────────────────────────────


def test_cooldown_suppresses_repeats():
    e = make_engine()
    t = T0
    e.process_event(ev(t=t, x=0.0, y=0.0))
    out1 = e.process_event(ev(t=t + timedelta(seconds=10), x=50.0, y=0.0))
    assert "ABNORMAL_SPEED" in rule_ids(out1)
    # Another burst 30 s later — inside the 120 s cooldown → suppressed
    out2 = e.process_event(ev(t=t + timedelta(seconds=40), x=200.0, y=0.0))
    assert "ABNORMAL_SPEED" not in rule_ids(out2)


def test_sweep_device_filter():
    e = make_engine()
    e.process_event(ev(device="D1", t=T0))
    e.process_event(ev(device="D2", t=T0))
    out = e.sweep(now=T0 + timedelta(seconds=500), device_ids=["D1"])
    assert {a.device_id for a in out} == {"D1"}


def test_reset_device_clears_state():
    e = make_engine()
    e.process_event(ev(t=T0))
    e.reset_device("D1")
    assert e.store.get("D1") is None
