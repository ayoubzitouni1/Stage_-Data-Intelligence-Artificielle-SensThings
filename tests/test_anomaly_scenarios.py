"""End-to-end regression: every demo scenario must trigger EXACTLY its
expected rules — the same check the demo UI's Run Demo displays as PASS/FAIL.

This is the engine's acceptance test: if a threshold or rule change breaks a
scenario's contract, this fails before the demo does.
"""

from app.demo.scenarios import DEMO_ZONES, build_scenarios
from app.services.anomaly import AnomalyEngine, AnomalyEngineConfig


def test_all_demo_scenarios_match_expectations():
    engine = AnomalyEngine(config=AnomalyEngineConfig(expect_position=True), zones=DEMO_ZONES)

    failures = []
    for sc in build_scenarios():
        engine.reset_device(sc.device_id)
        detected: set[str] = set()
        for kind, payload in sc.steps:
            if kind == "event":
                anomalies = engine.process_event(payload)
            else:
                anomalies = engine.sweep(now=payload, device_ids=[sc.device_id])
            detected.update(a.rule_id for a in anomalies)
        if detected != set(sc.expected):
            failures.append(f"{sc.name}: expected {sorted(sc.expected)}, got {sorted(detected)}")

    assert not failures, "\n".join(failures)
