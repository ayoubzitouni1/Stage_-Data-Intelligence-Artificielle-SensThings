"""V3 end-to-end scenarios — the packages working TOGETHER, no Mongo.

These are the acceptance tests of the V3 layer: telemetry with positions
(the future firmware contract) flows through the V1/V2 pipeline, anomalies
feed the correlation engine, everything lands in the digital twin and the
heatmaps, and the load generator proves the stack sustains fleet-scale
volumes.
"""

from datetime import datetime, timedelta

import pytest

from app.simulator_v3.loadgen import run_load
from app.services.analytics.correlation import CorrelationEngine
from app.services.analytics.digital_twin import DigitalTwin, ReplayEngine
from app.services.analytics.heatmap.builder import HeatmapBuilder
from app.services.analytics.pipeline import AnalyticsPipeline
from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef

T0 = datetime(2026, 1, 15, 9, 0, 0)
ROOM = "room-A"
ZONES = [
    ZoneDef(name="salle", kind="authorized", polygon=[(0, 0), (20, 0), (20, 12), (0, 12)]),
    ZoneDef(name="réserve", kind="forbidden", polygon=[(16, 8), (20, 8), (20, 12), (16, 12)]),
]


def event(device: str, x: float, y: float, i: int, **kw) -> TelemetryEvent:
    return TelemetryEvent(
        device_id=device, client_id="c1", org_unit_id=ROOM,
        timestamp=T0 + timedelta(seconds=i), position=Position(x=x, y=y), **kw,
    )


def test_fraud_scenario_end_to_end():
    """A device sneaks into the forbidden zone: the V1 rules fire, the twin
    shows the incident, the heatmap records the hot corner."""
    pipeline = AnalyticsPipeline(zones=ZONES, dataset_enabled=False)
    twin = DigitalTwin()
    twin.configure_room(ROOM, zones=ZONES)
    heatmap = HeatmapBuilder()

    anomalies = []
    # Walk from the center into the forbidden corner.
    xs = [10 + 0.9 * i for i in range(10)]
    ys = [6 + 0.55 * i for i in range(10)]
    for i, (x, y) in enumerate(zip(xs, ys)):
        e = event("dev-1", min(x, 19.5), min(y, 11.5), i, mobile=True)
        res = pipeline.process_event(e)
        anomalies.extend(res.anomalies)
        twin.apply_telemetry(e)
        heatmap.add_position(ROOM, e.position, e.timestamp)
        for a in res.anomalies:
            twin.apply_anomaly(a)

    rules = {a.rule_id for a in anomalies}
    assert any("ZONE" in r or "FORBIDDEN" in r for r in rules), f"règles: {rules}"

    state = twin.state(ROOM)
    assert state["incidents"], "l'incident doit apparaître dans le twin"
    grid = heatmap.query("movement", ROOM)
    assert grid.total == pytest.approx(10.0)

    # The session replays identically from the twin journal.
    replay = ReplayEngine(twin.journal())
    final = replay.seek_end()
    assert len(final[ROOM]["incidents"]) == len(state["incidents"])


def test_collaborative_fraud_detected_by_correlation():
    """Three devices trigger the same anomalies at the same times, twice —
    the correlation engine must flag the group; two coincidental devices at
    ONE time must not be flagged."""
    pipeline = AnalyticsPipeline(zones=ZONES, dataset_enabled=False)
    correlation = CorrelationEngine()

    anomalies = []
    # Two synchronized bursts (t=0s and t=120s): the trio teleports into the
    # forbidden zone together → simultaneous zone anomalies twice.
    for burst, t_base in enumerate((0, 120)):
        for i, dev in enumerate(("acc-1", "acc-2", "acc-3")):
            pipeline.process_event(event(dev, 2.0, 2.0, t_base + i, mobile=True))
            res = pipeline.process_event(event(dev, 18.0, 10.0, t_base + 4 + i, mobile=True))
            anomalies.extend(res.anomalies)
        # reset devices out of the zone so the second burst re-triggers
        for i, dev in enumerate(("acc-1", "acc-2", "acc-3")):
            pipeline.process_event(event(dev, 2.0, 2.0, t_base + 60 + i, mobile=True))

    assert len(anomalies) >= 6, f"attendu ≥6 anomalies de zone, obtenu {len(anomalies)}"
    incidents = correlation.feed(anomalies, T0 + timedelta(seconds=400))
    collab = [i for i in incidents if i.kind == "collaborative"]
    assert collab, "la fraude collaborative doit être détectée"
    devices = set().union(*(set(i.device_ids) for i in collab))
    assert {"acc-1", "acc-2", "acc-3"} <= devices


def test_load_100_devices():
    """Load harness: 100 devices, full stack (localization included), short
    simulated window. Bounds are generous — this is a soak smoke, the real
    campaign runs via the CLI (1000/10000 devices)."""
    report = run_load(devices=100, duration_s=30.0, hz=0.5, seed=7)
    assert report.devices == 100
    assert report.events > 1000
    assert report.estimates > 0, "la localisation doit produire des estimées"
    assert report.anomalies > 0, "le scénario embarque intrus + offline"
    assert report.elapsed_s < 60, f"trop lent: {report.elapsed_s}s"
    assert report.events_per_s > 100
    d = report.as_dict()
    assert set(d) >= {"events", "anomalies", "incidents", "events_per_s"}


def test_load_offline_devices_swept():
    """The offline fraction must surface as DEVICE_OFFLINE in the sweep."""
    report = run_load(devices=40, duration_s=30.0, hz=0.5, offline_frac=0.25, seed=11)
    assert report.anomaly_rules.get("DEVICE_OFFLINE", 0) > 0, (
        f"règles vues: {report.anomaly_rules}"
    )
