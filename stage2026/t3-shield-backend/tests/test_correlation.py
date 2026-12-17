"""Event correlation: sequences, collaboration, cascades, graph, idempotence."""

from datetime import datetime, timedelta

from app.services.analytics.correlation import (
    CorrelationConfig,
    CorrelationEngine,
    SequencePattern,
    SequenceStep,
    SlidingEventWindow,
)
from app.services.anomaly.events import AnomalyEvent, Severity

T0 = datetime(2026, 8, 1, 12, 0, 0)


def anomaly(
    device="D1",
    rule="DEVICE_OFFLINE",
    at=T0,
    severity=Severity.MEDIUM,
    category="connectivity",
    org="U1",
    client="C1",
):
    return AnomalyEvent(
        client_id=client,
        device_id=device,
        org_unit_id=org,
        rule_id=rule,
        category=category,
        severity=severity,
        title="t",
        message="m",
        detected_at=at,
    )


def fraud_batch(device="D1", start=T0, gaps=(60, 60)):
    """DEVICE_OFFLINE → ZONE_EXIT → SIGNAL_LOSS with the given gaps."""
    t1 = start + timedelta(seconds=gaps[0])
    t2 = t1 + timedelta(seconds=gaps[1])
    return [
        anomaly(device, "DEVICE_OFFLINE", start, Severity.MEDIUM, "connectivity"),
        anomaly(device, "ZONE_EXIT", t1, Severity.HIGH, "zone"),
        anomaly(device, "SIGNAL_LOSS", t2, Severity.MEDIUM, "connectivity"),
    ]


# ── Sequences ────────────────────────────────────────────────────────────────


def test_fraud_sequence_detected_in_order():
    engine = CorrelationEngine()
    incidents = engine.feed(fraud_batch(), now=T0 + timedelta(seconds=180))
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc.kind == "sequence"
    assert inc.pattern_id == "SEQ_FRAUDE_PROBABLE"
    assert inc.device_ids == ["D1"]
    assert inc.severity == Severity.CRITICAL
    assert inc.client_id == "C1" and inc.org_unit_id == "U1"
    assert 0.0 <= inc.score <= 1.0
    assert [e.rule_id for e in inc.evidence] == ["DEVICE_OFFLINE", "ZONE_EXIT", "SIGNAL_LOSS"]
    assert inc.window_start == T0 and inc.window_end == T0 + timedelta(seconds=120)
    assert "Fraude probable" in inc.title


def test_sequence_not_detected_out_of_order():
    engine = CorrelationEngine()
    batch = [
        anomaly("D1", "ZONE_EXIT", T0, Severity.HIGH, "zone"),
        anomaly("D1", "DEVICE_OFFLINE", T0 + timedelta(seconds=60)),
        anomaly("D1", "SIGNAL_LOSS", T0 + timedelta(seconds=120)),
    ]
    # ZONE_EXIT precedes the connectivity step → step 2 can never follow step 1.
    incidents = engine.feed(batch, now=T0 + timedelta(seconds=180))
    assert [i for i in incidents if i.kind == "sequence"] == []


def test_sequence_not_detected_when_gap_exceeded():
    engine = CorrelationEngine()
    # 350 s between offline and zone exit > max_gap_s=300 of that step.
    incidents = engine.feed(fraud_batch(gaps=(350, 50)), now=T0 + timedelta(seconds=450))
    assert [i for i in incidents if i.kind == "sequence"] == []


def test_sequence_not_detected_when_spread_beyond_window():
    engine = CorrelationEngine(CorrelationConfig(window_s=600.0))
    # Steps satisfy per-step gaps, but the first anomaly is older than the
    # window at feed time → pruned → no complete sequence.
    incidents = engine.feed(fraud_batch(gaps=(250, 250)), now=T0 + timedelta(seconds=700))
    assert [i for i in incidents if i.kind == "sequence"] == []


def test_sequence_dedup_feeding_twice_yields_one_incident():
    engine = CorrelationEngine()
    batch = fraud_batch()
    now = T0 + timedelta(seconds=180)
    first = engine.feed(batch, now=now)
    second = engine.feed(batch, now=now)
    assert len([i for i in first if i.kind == "sequence"]) == 1
    assert second == []


def test_out_of_order_arrival_across_feeds_still_matches():
    engine = CorrelationEngine()
    batch = fraud_batch()
    # Later steps arrive first; the offline anomaly arrives late.
    assert engine.feed([batch[1], batch[2]], now=T0 + timedelta(seconds=150)) == []
    incidents = engine.feed([batch[0]], now=T0 + timedelta(seconds=160))
    assert [i.pattern_id for i in incidents if i.kind == "sequence"] == ["SEQ_FRAUDE_PROBABLE"]


def test_score_monotonic_tighter_sequence_scores_higher():
    tight = CorrelationEngine().feed(fraud_batch(gaps=(10, 10)), now=T0 + timedelta(seconds=60))
    loose = CorrelationEngine().feed(fraud_batch(gaps=(290, 290)), now=T0 + timedelta(seconds=600))
    (tight_inc,) = [i for i in tight if i.kind == "sequence"]
    (loose_inc,) = [i for i in loose if i.kind == "sequence"]
    assert tight_inc.score > loose_inc.score


def test_custom_pattern_catalog_and_describe():
    pattern = SequencePattern(
        id="SEQ_TEST",
        name="Motif de test",
        steps=[
            SequenceStep(rule_ids={"LOW_BATTERY"}),
            SequenceStep(rule_ids={"DEVICE_OFFLINE"}, max_gap_s=60.0),
        ],
        severity=Severity.MEDIUM,
        base_score=0.5,
    )
    engine = CorrelationEngine(patterns=[pattern])
    catalog = engine.describe_patterns()
    assert [p["pattern_id"] for p in catalog] == ["SEQ_TEST"]
    assert catalog[0]["steps"][1]["rule_ids"] == ["DEVICE_OFFLINE"]
    incidents = engine.feed(
        [
            anomaly("D1", "LOW_BATTERY", T0, Severity.LOW, "data_quality"),
            anomaly("D1", "DEVICE_OFFLINE", T0 + timedelta(seconds=30)),
        ],
        now=T0 + timedelta(seconds=60),
    )
    assert [i.pattern_id for i in incidents] == ["SEQ_TEST"]


# ── Collaborative ────────────────────────────────────────────────────────────


def collab_batch(devices=("D1", "D2", "D3"), times=(0, 120)):
    """One ABNORMAL_SPEED per device at each occurrence time (±s of jitter)."""
    events = []
    for base in times:
        for k, dev in enumerate(devices):
            events.append(anomaly(
                dev, "ABNORMAL_SPEED",
                T0 + timedelta(seconds=base + 3 * k),
                Severity.MEDIUM, "movement",
            ))
    return events


def test_collaborative_group_detected_on_repeated_sync():
    engine = CorrelationEngine()
    incidents = engine.feed(collab_batch(), now=T0 + timedelta(seconds=200))
    collab = [i for i in incidents if i.kind == "collaborative"]
    assert len(collab) == 1
    inc = collab[0]
    assert inc.device_ids == ["D1", "D2", "D3"]
    assert inc.org_unit_id == "U1"
    assert inc.details["occurrences"] == 2
    assert 0.0 <= inc.score <= 1.0
    assert len(inc.evidence) == 6
    assert "synchronisés" in inc.message


def test_collaborative_single_coincidence_not_detected():
    engine = CorrelationEngine()
    incidents = engine.feed(collab_batch(devices=("D1", "D2"), times=(0,)), now=T0 + timedelta(seconds=60))
    assert [i for i in incidents if i.kind == "collaborative"] == []


def test_collaborative_dedup_on_refeed():
    engine = CorrelationEngine()
    batch = collab_batch()
    now = T0 + timedelta(seconds=200)
    first = engine.feed(batch, now=now)
    second = engine.feed(batch, now=now)
    assert len([i for i in first if i.kind == "collaborative"]) == 1
    assert second == []


def test_collaborative_requires_same_org_unit():
    engine = CorrelationEngine()
    events = []
    for base in (0, 120):
        events.append(anomaly("D1", "ABNORMAL_SPEED", T0 + timedelta(seconds=base),
                              Severity.MEDIUM, "movement", org="U1"))
        events.append(anomaly("D2", "ABNORMAL_SPEED", T0 + timedelta(seconds=base + 5),
                              Severity.MEDIUM, "movement", org="U2"))
    incidents = engine.feed(events, now=T0 + timedelta(seconds=200))
    assert [i for i in incidents if i.kind == "collaborative"] == []


# ── Cascades ─────────────────────────────────────────────────────────────────


def test_cascade_escalation_detected():
    engine = CorrelationEngine()
    batch = [
        anomaly("D9", "LOW_BATTERY", T0, Severity.LOW, "data_quality"),
        anomaly("D9", "UNUSUAL_BEHAVIOR", T0 + timedelta(seconds=60), Severity.MEDIUM, "behavior"),
        anomaly("D9", "ABNORMAL_SPEED", T0 + timedelta(seconds=120), Severity.HIGH, "movement"),
    ]
    incidents = engine.feed(batch, now=T0 + timedelta(seconds=180))
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc.kind == "cascade"
    assert inc.severity == Severity.HIGH
    assert inc.details["severities"] == ["low", "medium", "high"]
    assert len(inc.evidence) == 3
    # Idempotent on re-feed.
    assert engine.feed(batch, now=T0 + timedelta(seconds=200)) == []


def test_cascade_not_detected_without_escalation():
    engine = CorrelationEngine()
    batch = [
        anomaly("D9", "LOW_BATTERY", T0, Severity.HIGH, "data_quality"),
        anomaly("D9", "UNUSUAL_BEHAVIOR", T0 + timedelta(seconds=60), Severity.HIGH, "behavior"),
        anomaly("D9", "ABNORMAL_SPEED", T0 + timedelta(seconds=120), Severity.HIGH, "movement"),
    ]
    # Constant severity = no escalation.
    incidents = engine.feed(batch, now=T0 + timedelta(seconds=180))
    assert [i for i in incidents if i.kind == "cascade"] == []


# ── Window ───────────────────────────────────────────────────────────────────


def test_window_sorted_insertion_and_prune():
    win = SlidingEventWindow(window_s=600.0)
    a_late = anomaly("D1", "SIGNAL_LOSS", T0 + timedelta(seconds=100))
    a_early = anomaly("D1", "DEVICE_OFFLINE", T0)
    assert win.add(a_late) and win.add(a_early)
    assert not win.add(a_late)  # duplicate id rejected
    assert [a.rule_id for a in win.device_events("D1")] == ["DEVICE_OFFLINE", "SIGNAL_LOSS"]
    win.prune(now=T0 + timedelta(seconds=650))
    assert [a.rule_id for a in win.device_events("D1")] == ["SIGNAL_LOSS"]
    assert len(win) == 1


# ── Graph ────────────────────────────────────────────────────────────────────


def test_graph_export_structure_and_weights():
    engine = CorrelationEngine()
    batch = collab_batch()
    engine.feed(batch, now=T0 + timedelta(seconds=200))
    g = engine.graph().to_dict()
    assert set(g.keys()) == {"nodes", "edges"}
    node_ids = {n["id"] for n in g["nodes"]}
    assert {"device:D1", "device:D2", "device:D3", "rule:ABNORMAL_SPEED"} <= node_ids
    for n in g["nodes"]:
        assert set(n.keys()) == {"id", "kind", "label", "weight"}
    for e in g["edges"]:
        assert set(e.keys()) == {"source", "target", "weight", "kind"}
    co = {(e["source"], e["target"]): e["weight"] for e in g["edges"] if e["kind"] == "co_occurrence"}
    # Every pair co-occurred at 2 distinct times.
    assert co[("device:D1", "device:D2")] == 2.0
    assert co[("device:D1", "device:D3")] == 2.0
    assert co[("device:D2", "device:D3")] == 2.0
    triggered = [e for e in g["edges"] if e["kind"] == "triggered"]
    assert {(e["source"], e["target"]) for e in triggered} == {
        (f"device:D{i}", "rule:ABNORMAL_SPEED") for i in (1, 2, 3)
    }
    # 2 anomalies per device → weight 2, stable under re-feed of the SAME batch.
    engine.feed(batch, now=T0 + timedelta(seconds=220))
    g2 = engine.graph().to_dict()
    assert g2 == g
