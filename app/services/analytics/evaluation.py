"""Evaluation metrics — precision, recall, F1, false-positive rate.

Two harnesses:

  evaluate_scenarios() — the labeled demo scenarios are the ground truth.
    Grid = scenario × rule: expected & detected → TP; detected only → FP;
    expected only → FN; neither → TN. Per-rule metrics + micro-average.
    This is the regression gate: threshold/rule changes that degrade
    quality fail HERE before reaching production.

  evaluate_model() — score a fitted MLModel against labeled feature rows
    (weak rule labels or human labels) at its decision threshold.
"""

from pydantic import BaseModel

from app.services.anomaly import AnomalyEngine


def _prf(tp: int, fp: int, fn: int, tn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "fpr": round(fpr, 3),
    }


class RuleMetrics(BaseModel):
    rule_id: str
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    fpr: float = 0.0


class EvaluationReport(BaseModel):
    n_scenarios: int
    overall: dict
    per_rule: list[RuleMetrics]


def evaluate_scenarios(engine: AnomalyEngine | None = None) -> EvaluationReport:
    """Run every demo scenario and score detections vs expectations."""
    from app.demo.scenarios import DEMO_ZONES, build_scenarios
    from app.services.anomaly import AnomalyEngineConfig

    if engine is None:
        engine = AnomalyEngine(config=AnomalyEngineConfig(expect_position=True), zones=DEMO_ZONES)

    scenarios = build_scenarios()
    rule_ids = sorted({r.rule_id for r in engine.rules} | {rid for s in scenarios for rid in s.expected})

    counts: dict[str, dict[str, int]] = {rid: {"tp": 0, "fp": 0, "fn": 0, "tn": 0} for rid in rule_ids}

    for sc in scenarios:
        engine.reset_device(sc.device_id)
        detected: set[str] = set()
        for kind, payload in sc.steps:
            if kind == "event":
                detected.update(a.rule_id for a in engine.process_event(payload))
            else:
                detected.update(a.rule_id for a in engine.sweep(now=payload, device_ids=[sc.device_id]))
        expected = set(sc.expected)
        for rid in rule_ids:
            e, d = rid in expected, rid in detected
            key = "tp" if (e and d) else "fp" if d else "fn" if e else "tn"
            counts[rid][key] += 1

    per_rule = []
    tot = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for rid in rule_ids:
        c = counts[rid]
        for k in tot:
            tot[k] += c[k]
        per_rule.append(RuleMetrics(rule_id=rid, **c, **_prf(c["tp"], c["fp"], c["fn"], c["tn"])))

    # Rules never expected AND never detected carry no signal — keep them in
    # per_rule (they show coverage) but sort informative rows first.
    per_rule.sort(key=lambda r: (-(r.tp + r.fp + r.fn), r.rule_id))

    return EvaluationReport(
        n_scenarios=len(scenarios),
        overall=_prf(tot["tp"], tot["fp"], tot["fn"], tot["tn"]),
        per_rule=per_rule,
    )


def evaluate_model(model, X: list[list[float]], y: list[int], threshold: float = 0.97) -> dict:
    """Confusion metrics for a fitted MLModel on labeled feature rows."""
    scores = model.score(X)
    tp = fp = fn = tn = 0
    for s, label in zip(scores, y):
        pred = 1 if s >= threshold else 0
        if pred and label:
            tp += 1
        elif pred:
            fp += 1
        elif label:
            fn += 1
        else:
            tn += 1
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "threshold": threshold, **_prf(tp, fp, fn, tn)}
