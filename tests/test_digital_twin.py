"""Digital twin tests — live state, journaling, snapshots, deterministic
replay (play/pause/seek/speed). No Mongo."""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from app.services.analytics.digital_twin import (
    Candidate,
    DigitalTwin,
    InMemorySnapshotStore,
    ReplayEngine,
)
from app.services.analytics.digital_twin.twin import MAX_PATH_POINTS
from app.services.anomaly.events import AnomalyEvent, Position, Severity, TelemetryEvent, ZoneDef
from app.services.localization.models import PositionEstimate

T0 = datetime(2026, 1, 15, 9, 0, 0)
ROOM = "room-1"


def estimate(device: str, x: float, y: float, i: int) -> PositionEstimate:
    return PositionEstimate(
        device_id=device,
        timestamp=T0 + timedelta(seconds=i),
        position=Position(x=x, y=y),
        confidence=0.9,
        error_m=0.3,
        accuracy_m=0.6,
        speed_mps=0.8,
        heading_deg=45.0,
    )


def anomaly(device: str, i: int, rule="ZONE_EXIT", severity=Severity.HIGH) -> AnomalyEvent:
    return AnomalyEvent(
        client_id="c1",
        device_id=device,
        org_unit_id=ROOM,
        rule_id=rule,
        category="zone",
        severity=severity,
        title="Sortie de zone",
        message="Le device a quitté la zone autorisée",
        detected_at=T0 + timedelta(seconds=i),
    )


def build_session() -> DigitalTwin:
    """A small but complete session: moves, telemetry, anomaly, risk, candidate."""
    twin = DigitalTwin()
    twin.configure_room(ROOM, name="Salle 1", width_m=20, height_m=12, zones=[
        ZoneDef(name="autorisée", kind="authorized", polygon=[(0, 0), (20, 0), (20, 12), (0, 12)], org_unit_id=ROOM),
    ])
    twin.assign_candidate(ROOM, "d1", Candidate(id="cand-1", name="X", seat="3.4"), T0)
    for i in range(10):
        twin.apply_position(ROOM, estimate("d1", 1.0 + i, 2.0, i))
    twin.apply_telemetry(TelemetryEvent(
        device_id="d1", client_id="c1", org_unit_id=ROOM,
        timestamp=T0 + timedelta(seconds=10), mobile_battery_level=77,
    ))
    twin.apply_anomaly(anomaly("d1", 11))
    twin.apply_risk(ROOM, "d1", "elevated", 42.0, T0 + timedelta(seconds=12))
    return twin


# ── Live state ──


def test_twin_tracks_device_state():
    twin = build_session()
    state = twin.state(ROOM)
    assert state is not None
    dev = state["devices"]["d1"]
    assert dev["position"] == {"x": 10.0, "y": 2.0}
    assert dev["battery_pct"] == 77.0
    assert dev["risk_level"] == "elevated"
    assert dev["candidate"]["seat"] == "3.4"
    assert len(dev["path"]) == 10
    assert len(state["incidents"]) == 1
    assert state["incidents"][0]["kind"] == "zone"
    # State must be JSON-serializable as-is (API/WS contract).
    json.dumps(state)


def test_twin_path_is_bounded():
    twin = DigitalTwin()
    for i in range(MAX_PATH_POINTS + 50):
        twin.apply_position(ROOM, estimate("d1", 1.0, 1.0, i))
    assert len(twin.state(ROOM)["devices"]["d1"]["path"]) == MAX_PATH_POINTS


def test_twin_incident_dedup():
    twin = DigitalTwin()
    a = anomaly("d1", 5)
    twin.apply_anomaly(a)
    twin.apply_anomaly(a)
    assert len(twin.state(ROOM)["incidents"]) == 1


def test_twin_zone_filtering_on_configure():
    twin = DigitalTwin()
    twin.configure_room(ROOM, zones=[
        ZoneDef(name="ici", kind="authorized", polygon=[(0, 0), (1, 0), (0, 1)], org_unit_id=ROOM),
        ZoneDef(name="globale", kind="forbidden", polygon=[(0, 0), (1, 0), (0, 1)], org_unit_id=None),
        ZoneDef(name="ailleurs", kind="forbidden", polygon=[(0, 0), (1, 0), (0, 1)], org_unit_id="room-2"),
    ])
    names = [z["name"] for z in twin.state(ROOM)["zones"]]
    assert names == ["ici", "globale"]


# ── Snapshots ──


def test_snapshot_sequence_and_store():
    twin = build_session()
    s1 = twin.snapshot(ROOM)
    twin.apply_position(ROOM, estimate("d1", 5.0, 5.0, 20))
    s2 = twin.snapshot(ROOM)
    assert (s1.seq, s2.seq) == (1, 2)
    assert s2.state["devices"]["d1"]["position"]["x"] == 5.0

    store = InMemorySnapshotStore(max_per_room=10)

    async def roundtrip():
        await store.save(s1)
        await store.save(s2)
        latest = await store.list_snapshots(ROOM, limit=1)
        assert latest[0].seq == 2
        assert (await store.get(ROOM, 1)).taken_at == s1.taken_at
        assert await store.get(ROOM, 99) is None

    asyncio.run(roundtrip())


# ── Replay ──


def test_replay_reproduces_live_state_exactly():
    live = build_session()
    replay = ReplayEngine(live.journal())
    final = replay.seek_end()
    assert final[ROOM]["devices"]["d1"]["position"] == live.state(ROOM)["devices"]["d1"]["position"]
    assert final[ROOM]["devices"]["d1"]["risk_level"] == "elevated"
    assert len(final[ROOM]["incidents"]) == len(live.state(ROOM)["incidents"])


def test_replay_journal_survives_json_round_trip():
    live = build_session()
    records = json.loads(json.dumps(live.export_journal()))
    replay = ReplayEngine(DigitalTwin.import_journal(records))
    final = replay.seek_end()
    assert final[ROOM]["devices"]["d1"]["position"] == live.state(ROOM)["devices"]["d1"]["position"]


def test_replay_pause_and_speed():
    live = build_session()
    replay = ReplayEngine(live.journal())

    # Paused: advancing real time applies nothing.
    replay.advance(100.0)
    assert replay.progress == 0.0

    # 2× speed: 3 real seconds = 6 simulated seconds → positions t≤6 applied.
    replay.play()
    replay.set_speed(2.0)
    state = replay.advance(3.0)
    x = state[ROOM]["devices"]["d1"]["position"]["x"]
    assert x == pytest.approx(7.0), "à t=6s la position simulée doit être x=7"

    replay.pause()
    replay.advance(50.0)
    assert replay.state(ROOM)["devices"]["d1"]["position"]["x"] == pytest.approx(x)


def test_replay_seek_backward():
    live = build_session()
    replay = ReplayEngine(live.journal())
    replay.seek_end()
    assert replay.state(ROOM)["devices"]["d1"]["risk_level"] == "elevated"

    replay.seek(T0 + timedelta(seconds=3))
    dev = replay.state(ROOM)["devices"]["d1"]
    assert dev["position"]["x"] == pytest.approx(4.0)
    assert dev["risk_level"] is None, "le seek arrière doit oublier le futur"


def test_replay_step_frame_by_frame():
    live = build_session()
    replay = ReplayEngine(live.journal())
    replay.step(2)  # candidate + first position
    dev = replay.state(ROOM)["devices"]["d1"]
    assert dev["position"]["x"] == pytest.approx(1.0)
    assert 0.0 < replay.progress < 1.0


def test_replay_rejects_bad_speed():
    replay = ReplayEngine([])
    with pytest.raises(ValueError):
        replay.set_speed(0)
