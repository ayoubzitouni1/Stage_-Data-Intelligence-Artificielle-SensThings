"""AnalyticsPipeline: end-to-end orchestration without DB or sklearn."""

from datetime import datetime, timedelta

from app.services.analytics import AnalyticsPipeline
from app.services.analytics.dataset import ALL_COLUMNS
from app.services.anomaly import AnomalyEngine, AnomalyEngineConfig
from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef

T0 = datetime(2026, 7, 15, 9, 0, 0)
# Long corridor so a 30-step walk never bounces/teleports (a reset from
# x=56 to x=1 would be a POSITION_JUMP — the "normal" walk must stay clean).
AUTH = ZoneDef(name="salle", kind="authorized", polygon=[(0, 0), (200, 0), (200, 20), (0, 20)])


def make_pipeline() -> AnalyticsPipeline:
    return AnalyticsPipeline(
        engine=AnomalyEngine(config=AnomalyEngineConfig(expect_position=True), zones=[AUTH]),
    )


def ev(device="D1", t=T0, x=1.0, y=1.0, **kw):
    defaults = dict(mobile_battery_level=80)
    defaults.update(kw)
    return TelemetryEvent(device_id=device, timestamp=t, position=Position(x=x, y=y), **defaults)


def walk(pipe, n=30, device="D1", speed=0.5, dt=10):
    x, res = 1.0, None
    for i in range(n):
        x = min(195.0, x + speed * dt)
        res = pipe.process_event(ev(device=device, t=T0 + timedelta(seconds=dt * (i + 1)), x=x))
    return res


def test_pipeline_produces_all_artifacts():
    pipe = make_pipeline()
    res = walk(pipe, 30)
    assert res.features.speed_mps is not None
    assert res.risk.level in ("normal", "elevated", "high", "critical")
    assert pipe.trajectory.get("D1").stats().n_points == 30
    assert len(pipe.timeline.get("D1")) > 0
    assert len(pipe.dataset) == 30


def test_anomaly_gets_explanation_with_baseline():
    pipe = make_pipeline()
    walk(pipe, 30)
    # Burst: 5 m/s → ABNORMAL_SPEED (+ UNUSUAL_BEHAVIOR, mature profile)
    res = pipe.process_event(ev(t=T0 + timedelta(seconds=302), x=30.0, y=10.0))
    assert res.anomalies
    assert len(res.explanations) == len(res.anomalies)
    exp = res.explanations[0]
    assert exp.summary
    assert any(f.source == "rule" for f in exp.factors)
    # Profile is mature (30 events) → behavioural factors present
    assert any(f.source == "profile" for f in exp.factors)


def test_risk_rises_on_anomalies_and_timeline_records_transition():
    pipe = make_pipeline()
    res_normal = walk(pipe, 30)
    assert res_normal.risk.level == "normal"
    res = pipe.process_event(ev(t=T0 + timedelta(seconds=302), x=30.0, y=10.0))
    assert res.risk.risk > res_normal.risk.risk
    kinds = {e.kind for e in pipe.timeline.get("D1")}
    assert "anomaly" in kinds
    if res.risk_level_changed:
        assert "risk" in kinds


def test_sweep_path_updates_risk_and_timeline():
    pipe = make_pipeline()
    walk(pipe, 5)
    sweep = pipe.sweep(now=T0 + timedelta(seconds=500), device_ids=["D1"])
    assert any(a.rule_id == "DEVICE_OFFLINE" for a in sweep.anomalies)
    assert "D1" in sweep.risks
    assert sweep.risks["D1"].risk > 0
    assert len(sweep.explanations) == len(sweep.anomalies)


def test_dataset_csv_export():
    pipe = make_pipeline()
    walk(pipe, 10)
    csv_text = pipe.dataset.to_csv_text()
    lines = csv_text.strip().split("\n")
    assert lines[0] == ",".join(ALL_COLUMNS)
    assert len(lines) == 11  # header + 10 rows
    X, y = pipe.dataset.feature_matrix()
    assert len(X) == 10 and len(y) == 10


def test_reset_device_clears_all_layers():
    pipe = make_pipeline()
    walk(pipe, 10)
    pipe.reset_device("D1")
    assert pipe.trajectory.get("D1") is None
    assert pipe.timeline.get("D1") == []
    assert pipe.profiles.get("D1") is None
    assert pipe.risk.last("D1") is None


def test_trajectory_segments_cut_on_gap():
    pipe = make_pipeline()
    pipe.process_event(ev(t=T0, x=1.0))
    pipe.process_event(ev(t=T0 + timedelta(seconds=10), x=2.0))
    # 300 s gap > gap_cut (180 s) → new segment
    pipe.process_event(ev(t=T0 + timedelta(seconds=310), x=3.0))
    traj = pipe.trajectory.get("D1")
    assert traj.stats().n_segments == 2
