"""Localization layer tests — fusion math, Kalman benefit, dead reckoning,
trajectory analytics, simulator determinism. Pure compute, no Mongo."""

from datetime import datetime, timedelta

import pytest

from app.services.anomaly.events import Position
from app.services.localization import (
    AnchorDef,
    DefaultLocalizationEngine,
    KalmanFilter2D,
    LocalizationConfig,
    PositionEstimate,
    RadioReading,
    RoomSimulator,
    SensorFrame,
    Trajectory,
    TrajectoryAnalyzer,
    WeightedFusionEngine,
)
from app.services.localization.evaluation import evaluate_engine
from app.services.localization.fusion import rssi_to_distance_m
from app.services.localization.simulator import default_anchors

T0 = datetime(2026, 1, 15, 9, 0, 0)
CFG = LocalizationConfig()
ANCHORS = default_anchors(CFG.room_width_m, CFG.room_height_m)


def uwb_frame(device: str, x: float, y: float, t: datetime) -> SensorFrame:
    """Noise-free UWB frame at the true position (x, y)."""
    readings = [
        RadioReading(
            anchor_id=a.id,
            source="uwb",
            distance_m=((x - a.x) ** 2 + (y - a.y) ** 2) ** 0.5,
        )
        for a in ANCHORS
        if a.kind == "uwb"
    ]
    return SensorFrame(device_id=device, timestamp=t, radio=readings)


# ── Fusion ──


def test_rssi_path_loss_round_trip():
    cfg = LocalizationConfig()
    for d in (0.5, 1.0, 3.0, 10.0):
        rssi = cfg.tx_power_dbm_at_1m - 10 * cfg.path_loss_exponent * __import__("math").log10(d)
        assert rssi_to_distance_m(rssi, cfg.tx_power_dbm_at_1m, cfg.path_loss_exponent) == pytest.approx(d, rel=1e-6)


def test_trilateration_exact_on_perfect_ranges():
    fusion = WeightedFusionEngine(CFG)
    fix = fusion.fuse(uwb_frame("d1", 7.5, 4.2, T0), ANCHORS)
    assert fix is not None
    assert fix.x == pytest.approx(7.5, abs=1e-6)
    assert fix.y == pytest.approx(4.2, abs=1e-6)
    assert fix.residual_m == pytest.approx(0.0, abs=1e-6)
    assert fix.n_anchors == 4
    assert 0.0 <= fix.confidence <= 1.0


def test_fusion_needs_min_anchors():
    fusion = WeightedFusionEngine(CFG)
    frame = uwb_frame("d1", 5.0, 5.0, T0)
    frame.radio = frame.radio[:2]  # below min_anchors=3
    assert fusion.fuse(frame, ANCHORS) is None


def test_fusion_ignores_unknown_anchors_and_empty_readings():
    fusion = WeightedFusionEngine(CFG)
    frame = uwb_frame("d1", 5.0, 5.0, T0)
    frame.radio.append(RadioReading(anchor_id="ghost", source="uwb", distance_m=1.0))
    frame.radio.append(RadioReading(anchor_id="uwb-nw", source="uwb"))  # no value
    fix = fusion.fuse(frame, ANCHORS)
    assert fix is not None and fix.x == pytest.approx(5.0, abs=1e-6)


# ── Kalman ──


def test_kalman_initializes_then_smooths():
    kf = KalmanFilter2D(process_noise=0.6)
    assert not kf.initialized
    kf.update(5.0, 5.0, 0.5)
    assert kf.initialized
    # Feed noisy measurements of a static point — estimate must tighten.
    import random

    rng = random.Random(1)
    for _ in range(30):
        kf.predict(1.0)
        kf.update(5.0 + rng.gauss(0, 0.5), 5.0 + rng.gauss(0, 0.5), 0.5)
    x, y, vx, vy = kf.state
    assert abs(x - 5.0) < 0.4 and abs(y - 5.0) < 0.4
    assert abs(vx) < 0.3 and abs(vy) < 0.3
    assert kf.position_sigma_m < 0.5


def test_kalman_improves_over_raw_fusion_on_noisy_walk():
    sim = RoomSimulator(seed=7)
    frames, truth = sim.generate("d1", duration_s=120, profile="invigilator")

    raw = DefaultLocalizationEngine(sim.anchors, LocalizationConfig(kalman_enabled=False))
    kal = DefaultLocalizationEngine(sim.anchors, LocalizationConfig(kalman_enabled=True))
    raw_report = evaluate_engine(raw, frames, truth)
    kal_report = evaluate_engine(kal, frames, truth)

    assert kal_report.rmse_m < 1.0, "UWB + Kalman doit rester sous le mètre"
    assert kal_report.rmse_m <= raw_report.rmse_m * 1.05, (
        f"Kalman ({kal_report.rmse_m:.3f}) devrait lisser le brut ({raw_report.rmse_m:.3f})"
    )


# ── Engine behaviour ──


def test_estimate_fields_sane():
    engine = DefaultLocalizationEngine(ANCHORS, CFG)
    est = None
    for i in range(10):
        est = engine.process(uwb_frame("d1", 3.0 + i * 0.8, 4.0, T0 + timedelta(seconds=i)))
    assert isinstance(est, PositionEstimate)
    assert 0.0 <= est.confidence <= 1.0
    assert est.error_m > 0 and est.accuracy_m == pytest.approx(est.error_m * 2, rel=1e-6)
    assert est.method == "fusion+kalman"
    assert est.speed_mps is not None and 0.0 < est.speed_mps < 2.0
    assert est.heading_deg is not None and 0.0 <= est.heading_deg < 360.0
    assert est.sources == ["uwb"]


def test_dead_reckoning_bridges_radio_blackout():
    sim = RoomSimulator(seed=11)
    frames, _truth = sim.generate("d1", duration_s=60, profile="invigilator", blackouts=[(30.0, 36.0)])
    engine = DefaultLocalizationEngine(sim.anchors, LocalizationConfig())
    methods = [e.method for f in frames if (e := engine.process(f)) is not None]
    assert "dead_reckoning" in methods, "le DR doit combler la coupure radio"
    # DR estimates keep positions inside the room
    engine2 = DefaultLocalizationEngine(sim.anchors, LocalizationConfig())
    for f in frames:
        e = engine2.process(f)
        if e is not None:
            assert 0.0 <= e.position.x <= CFG.room_width_m
            assert 0.0 <= e.position.y <= CFG.room_height_m


def test_dead_reckoning_gives_up_after_max_silence():
    engine = DefaultLocalizationEngine(ANCHORS, LocalizationConfig(dead_reckoning_max_s=5.0))
    engine.process(uwb_frame("d1", 5.0, 5.0, T0))
    # 20 s of IMU-only frames: DR must stop after 5 s
    late = SensorFrame(device_id="d1", timestamp=T0 + timedelta(seconds=20), radio=[])
    assert engine.process(late) is None


def test_out_of_order_frame_dropped():
    engine = DefaultLocalizationEngine(ANCHORS, CFG)
    engine.process(uwb_frame("d1", 5.0, 5.0, T0))
    assert engine.process(uwb_frame("d1", 5.0, 5.0, T0 - timedelta(seconds=5))) is None


def test_glitch_fix_gated():
    engine = DefaultLocalizationEngine(ANCHORS, CFG)
    for i in range(5):
        engine.process(uwb_frame("d1", 2.0, 2.0, T0 + timedelta(seconds=i)))
    # Teleport 15 m in 1 s (impossible at max_speed 4 m/s) → fix rejected,
    # engine falls back to prediction instead of jumping.
    est = engine.process(uwb_frame("d1", 17.0, 10.0, T0 + timedelta(seconds=5)))
    assert est is not None
    assert abs(est.position.x - 2.0) < 2.0, "le glitch ne doit pas téléporter l'estimée"


def test_reset_device_forgets_state():
    engine = DefaultLocalizationEngine(ANCHORS, CFG)
    engine.process(uwb_frame("d1", 5.0, 5.0, T0))
    engine.reset_device("d1")
    est = engine.process(uwb_frame("d1", 9.0, 3.0, T0 + timedelta(seconds=1)))
    assert est is not None and est.speed_mps in (None, 0.0)


# ── Trajectory analytics ──


def _square_trajectory() -> Trajectory:
    traj = Trajectory(device_id="d1")
    path: list[tuple[float, float]] = []
    for i in range(6):
        path.append((float(i), 0.0))          # → east
    for i in range(1, 6):
        path.append((5.0, float(i)))          # ↑ north
    for i in range(1, 6):
        path.append((5.0 - i, 5.0))           # ← west
    for i, (x, y) in enumerate(path):
        traj.add(
            PositionEstimate(
                device_id="d1",
                timestamp=T0 + timedelta(seconds=i),
                position=Position(x=x, y=y),
                confidence=1.0,
                error_m=0.1,
                accuracy_m=0.2,
            )
        )
    return traj


def test_trajectory_analyzer_square_path():
    stats = TrajectoryAnalyzer().analyze(_square_trajectory())
    assert stats.distance_m == pytest.approx(15.0, abs=1e-6)  # 5 + 5 + 5 legs
    assert stats.n_turns == 2, "deux virages à 90°"
    assert all(a == pytest.approx(90.0, abs=1.0) for a in stats.turn_angles_deg)
    assert stats.time_moving_s == pytest.approx(stats.duration_s, abs=1e-6)
    assert stats.time_still_s == 0.0
    assert stats.speed_mean_mps == pytest.approx(1.0, abs=1e-6)
    assert stats.bbox == (0.0, 0.0, 5.0, 5.0)


def test_trajectory_analyzer_stillness():
    traj = Trajectory(device_id="d1")
    for i in range(30):
        traj.add(
            PositionEstimate(
                device_id="d1",
                timestamp=T0 + timedelta(seconds=i),
                position=Position(x=3.0 + (0.01 if i % 2 else -0.01), y=3.0),
                confidence=1.0,
                error_m=0.1,
                accuracy_m=0.2,
            )
        )
    stats = TrajectoryAnalyzer().analyze(traj)
    assert stats.time_still_s == pytest.approx(stats.duration_s, abs=1e-6)
    assert stats.n_turns == 0
    assert stats.distance_m < 1.0


def test_trajectory_bounded():
    traj = Trajectory(device_id="d1", max_points=10)
    for i in range(25):
        traj.add(
            PositionEstimate(
                device_id="d1",
                timestamp=T0 + timedelta(seconds=i),
                position=Position(x=float(i % 5), y=0.0),
                confidence=1.0,
                error_m=0.1,
                accuracy_m=0.2,
            )
        )
    assert len(traj) == 10


# ── Simulator & evaluation ──


def test_simulator_deterministic_under_seed():
    f1, t1 = RoomSimulator(seed=3).generate("d1", duration_s=30)
    f2, t2 = RoomSimulator(seed=3).generate("d1", duration_s=30)
    assert t1 == t2
    assert [f.model_dump() for f in f1] == [f.model_dump() for f in f2]


def test_simulator_profiles_differ():
    _, still = RoomSimulator(seed=5).generate("d1", duration_s=60, profile="static")
    _, moving = RoomSimulator(seed=5).generate("d1", duration_s=60, profile="invigilator")

    def spread(tr):
        xs = [x for _, x, _ in tr]
        ys = [y for _, _, y in tr]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))

    assert spread(still) < 1.0 < spread(moving)


def test_simulator_rejects_unknown_profile():
    with pytest.raises(ValueError):
        RoomSimulator().generate("d1", profile="teleporter")


def test_end_to_end_accuracy_report():
    sim = RoomSimulator(seed=21)
    frames, truth = sim.generate("d1", duration_s=90, profile="wanderer")
    engine = DefaultLocalizationEngine(sim.anchors, LocalizationConfig())
    report = evaluate_engine(engine, frames, truth)
    assert report.n_matched > 60
    assert report.rmse_m < 1.2
    assert report.cep50_m <= report.cep95_m <= report.max_error_m
    d = report.as_dict()
    assert set(d) >= {"rmse_m", "cep50_m", "cep95_m", "coverage"}
