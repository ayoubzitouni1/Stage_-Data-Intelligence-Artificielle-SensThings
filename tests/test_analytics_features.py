"""FeatureExtractor: the single feature contract."""

from datetime import datetime, timedelta

from app.services.analytics.features import FEATURE_NAMES, FeatureExtractor
from app.services.anomaly import AnomalyEngine, AnomalyEngineConfig
from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef

T0 = datetime(2026, 7, 15, 9, 0, 0)
AUTH = ZoneDef(name="salle", kind="authorized", polygon=[(0, 0), (10, 0), (10, 10), (0, 10)])


def ev(t=T0, x=None, y=None, **kw):
    pos = Position(x=x, y=y) if x is not None else None
    defaults = dict(mobile_battery_level=80)
    defaults.update(kw)
    return TelemetryEvent(device_id="D1", timestamp=t, position=pos, **defaults)


def test_feature_vector_order_and_length():
    engine = AnomalyEngine(config=AnomalyEngineConfig())
    fx = FeatureExtractor()
    engine.process_event(ev(x=1.0, y=1.0))
    state = engine.store.get("D1")
    fv = fx.extract(state, state.last_event, state.last_metrics)
    values = fv.as_list()
    assert len(values) == len(FEATURE_NAMES)
    assert all(isinstance(v, float) for v in values)


def test_motion_features():
    engine = AnomalyEngine(config=AnomalyEngineConfig())
    fx = FeatureExtractor()
    engine.process_event(ev(t=T0, x=0.0, y=0.0))
    engine.process_event(ev(t=T0 + timedelta(seconds=10), x=10.0, y=0.0, mobile_battery_level=78))
    state = engine.store.get("D1")
    fv = fx.extract(state, state.last_event, state.last_metrics)
    assert fv.speed_mps == 1.0
    assert fv.gap_s == 10.0
    assert fv.distance_m == 10.0
    assert fv.battery_delta == -2.0
    assert fv.has_position == 1.0


def test_zone_features():
    engine = AnomalyEngine(config=AnomalyEngineConfig(), zones=[AUTH])
    fx = FeatureExtractor(zones=[AUTH])
    engine.process_event(ev(x=5.0, y=5.0))
    state = engine.store.get("D1")
    fv = fx.extract(state, state.last_event, state.last_metrics)
    assert fv.in_authorized == 1.0
    # Outside
    engine.process_event(ev(t=T0 + timedelta(seconds=30), x=50.0, y=50.0))
    fv = fx.extract(state, state.last_event, state.last_metrics)
    assert fv.in_authorized == 0.0


def test_missing_position_features_are_none():
    engine = AnomalyEngine(config=AnomalyEngineConfig())
    fx = FeatureExtractor()
    engine.process_event(ev())
    state = engine.store.get("D1")
    fv = fx.extract(state, state.last_event, state.last_metrics)
    assert fv.has_position == 0.0
    assert fv.speed_mps is None
    assert fv.as_list()[FEATURE_NAMES.index("speed_mps")] == 0.0
