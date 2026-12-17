"""MLOps layer: drift statistics, monitors, versioning, registry, tracking,
auto-retraining orchestration.

Pure stdlib — no sklearn, no Mongo. Trainer/evaluator are fakes; the clock is
injected wherever cooldowns or ordering matter.
"""

import random

import pytest

from app.services.analytics.features import FEATURE_NAMES
from app.services.analytics.mlops import (
    ConceptDriftMonitor,
    DatasetVersioning,
    ExperimentTracker,
    FeatureDriftMonitor,
    MLOpsConfig,
    ModelRegistry,
    PredictionDriftMonitor,
    RetrainingOrchestrator,
    build_mlops_status,
    ks_statistic,
    psi,
)

RNG = random.Random(42)
N_FEATURES = len(FEATURE_NAMES)


def gauss_sample(n, mu=0.0, sigma=1.0, seed=1):
    rng = random.Random(seed)
    return [rng.gauss(mu, sigma) for _ in range(n)]


def make_rows(n, shift_col=None, shift=0.0, seed=7):
    """n rows in FEATURE_NAMES order, N(0,1) everywhere, one column shiftable."""
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        row = [rng.gauss(0, 1) for _ in range(N_FEATURES)]
        if shift_col is not None:
            row[shift_col] += shift
        rows.append(row)
    return rows


# ── PSI / KS ─────────────────────────────────────────────────────────────────


def test_psi_near_zero_on_identical_distributions():
    a = gauss_sample(500, seed=1)
    b = gauss_sample(500, seed=2)  # same distribution, different draw
    assert psi(a, a) == pytest.approx(0.0, abs=1e-9)
    assert psi(a, b) < 0.1


def test_psi_large_on_shifted_distribution():
    a = gauss_sample(500, mu=0.0, seed=1)
    b = gauss_sample(500, mu=3.0, seed=2)
    assert psi(a, b) > 0.5


def test_psi_empty_inputs_are_zero():
    assert psi([], [1.0, 2.0]) == 0.0
    assert psi([1.0, 2.0], []) == 0.0


def test_ks_bounds_and_shift_detection():
    a = gauss_sample(400, seed=3)
    b = gauss_sample(400, seed=4)
    same = ks_statistic(a, b)
    shifted = ks_statistic(a, gauss_sample(400, mu=2.5, seed=5))
    disjoint = ks_statistic([0.0] * 50, [10.0] * 50)
    for v in (same, shifted, disjoint):
        assert 0.0 <= v <= 1.0
    assert same < 0.15
    assert shifted > 0.5
    assert disjoint == 1.0


def test_ks_detects_shift_on_constant_reference():
    # PSI collapses to one bin here; KS must still catch the move.
    assert ks_statistic([1.0] * 200, [2.0] * 100) == 1.0


# ── Feature drift monitor ────────────────────────────────────────────────────


def test_feature_monitor_flags_only_shifted_column():
    mon = FeatureDriftMonitor(MLOpsConfig())
    mon.set_reference(make_rows(300, seed=1))
    mon.observe(make_rows(150, shift_col=0, shift=4.0, seed=2))
    rep = mon.report()
    assert rep.drifted is True
    assert rep.details[FEATURE_NAMES[0]]["drifted"] is True
    others = [n for n in FEATURE_NAMES[1:] if rep.details[n]["drifted"]]
    assert others == []
    assert rep.top_features == [FEATURE_NAMES[0]]
    assert FEATURE_NAMES[0] in rep.message
    d = rep.as_dict()
    assert d["drifted"] is True and d["kind"] == "features"


def test_feature_monitor_no_drift_on_same_distribution():
    mon = FeatureDriftMonitor(MLOpsConfig())
    mon.set_reference(make_rows(300, seed=1))
    mon.observe(make_rows(150, seed=9))
    rep = mon.report()
    assert rep.drifted is False
    assert rep.top_features == []


def test_feature_monitor_insufficient_data_never_drifts():
    mon = FeatureDriftMonitor(MLOpsConfig())
    mon.set_reference(make_rows(300, seed=1))
    mon.observe(make_rows(10, shift_col=0, shift=50.0, seed=2))  # < min_current_size
    rep = mon.report()
    assert rep.drifted is False
    assert "insuffisantes" in rep.message


def test_feature_monitor_rejects_bad_row_width():
    mon = FeatureDriftMonitor(MLOpsConfig())
    with pytest.raises(ValueError):
        mon.set_reference([[1.0, 2.0]])


# ── Prediction drift monitor ─────────────────────────────────────────────────


def test_prediction_monitor_detects_score_shift():
    mon = PredictionDriftMonitor(MLOpsConfig())
    rng = random.Random(11)
    mon.set_reference([rng.uniform(0.0, 0.4) for _ in range(300)])
    mon.observe([rng.uniform(0.6, 1.0) for _ in range(100)])
    rep = mon.report()
    assert rep.drifted is True
    assert rep.kind == "predictions"


def test_prediction_monitor_stable_scores():
    mon = PredictionDriftMonitor(MLOpsConfig())
    mon.set_reference(gauss_sample(1000, mu=0.3, sigma=0.05, seed=1))
    mon.observe(gauss_sample(500, mu=0.3, sigma=0.05, seed=2))
    assert mon.report().drifted is False


# ── Concept drift monitor ────────────────────────────────────────────────────


def test_concept_monitor_detects_agreement_drop():
    mon = ConceptDriftMonitor(MLOpsConfig())
    # Reference: rules and ML agree 95% of the time.
    ref_rules = [0] * 190 + [1] * 10
    ref_ml = [0] * 180 + [1] * 20  # agreement = 190/200 = 0.95
    mon.set_reference(ref_rules, ref_ml)
    # Current: agreement collapses to 50%.
    mon.observe([0, 1] * 50, [1, 1] * 50)
    rep = mon.report()
    assert rep.drifted is True
    assert rep.details["agreement_drop"] > 0.1
    assert rep.kind == "concept"


def test_concept_monitor_stable_agreement():
    mon = ConceptDriftMonitor(MLOpsConfig())
    mon.set_reference([0] * 100 + [1] * 20, [0] * 100 + [1] * 20)
    mon.observe([0] * 50 + [1] * 10, [0] * 50 + [1] * 10)
    assert mon.report().drifted is False


def test_concept_monitor_length_mismatch():
    mon = ConceptDriftMonitor(MLOpsConfig())
    with pytest.raises(ValueError):
        mon.set_reference([0, 1], [0])


# ── Dataset versioning ───────────────────────────────────────────────────────


def test_snapshot_deterministic_and_idempotent(tmp_path):
    dv = DatasetVersioning(str(tmp_path / "datasets"))
    rows = make_rows(20, seed=5)
    v1 = dv.snapshot(rows, metadata={"source": "test"})
    v2 = dv.snapshot(list(rows))  # same content → same id
    assert v1 == v2
    assert len(dv.list()) == 1
    manifest = dv.get(v1)
    assert manifest["row_count"] == 20
    assert manifest["columns"] == FEATURE_NAMES
    assert manifest["metadata"] == {"source": "test"}


def test_snapshot_diff_and_reload(tmp_path):
    dv = DatasetVersioning(str(tmp_path))
    rows_a = make_rows(20, seed=5)
    rows_b = make_rows(30, seed=6)
    va = dv.snapshot(rows_a)
    vb = dv.snapshot(rows_b, parent=va)
    assert va != vb
    d = dv.diff(va, vb)
    assert d["row_delta"] == 10 and d["identical"] is False
    assert dv.get(vb)["parent"] == va
    reloaded = dv.load_rows(va)
    assert reloaded == [[float(v) for v in row] for row in rows_a]
    with pytest.raises(KeyError):
        dv.get("nope")


# ── Model registry ───────────────────────────────────────────────────────────


def _artifact(tmp_path, content="model-bytes"):
    p = tmp_path / f"model-{content}.joblib"
    p.write_text(content)
    return str(p)


def test_registry_register_promote_rollback_compare(tmp_path):
    reg = ModelRegistry(str(tmp_path / "registry"))
    v1 = reg.register(_artifact(tmp_path, "a"), "iforest", {"f1": 0.70}, params={"n": 100})
    v2 = reg.register(_artifact(tmp_path, "b"), "iforest", {"f1": 0.80})
    assert (v1, v2) == ("v0001", "v0002")
    assert reg.get_champion("iforest") is None

    reg.promote("iforest", v1)
    assert reg.get_champion("iforest")["version"] == v1
    reg.promote("iforest", v2)
    assert reg.get_champion("iforest")["version"] == v2

    cmp = reg.compare("iforest", v1, v2)
    assert cmp["metrics"]["f1"]["delta"] == pytest.approx(0.10)

    restored = reg.rollback("iforest")
    assert restored == v1
    assert reg.get_champion("iforest")["version"] == v1
    # Artifacts are never deleted.
    assert len(reg.list_versions("iforest")) == 2


def test_registry_champion_persists_across_reinstantiation(tmp_path):
    root = str(tmp_path / "registry")
    reg = ModelRegistry(root)
    v1 = reg.register(_artifact(tmp_path, "x"), "lof", {"f1": 0.5})
    reg.promote("lof", v1)

    reg2 = ModelRegistry(root)
    champ = reg2.get_champion("lof")
    assert champ is not None and champ["version"] == v1
    assert reg2.list_versions("lof")[0]["metrics"] == {"f1": 0.5}


def test_registry_errors(tmp_path):
    reg = ModelRegistry(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        reg.register(str(tmp_path / "missing.bin"), "m", {})
    with pytest.raises(KeyError):
        reg.get_metadata("m", "v0001")
    with pytest.raises(ValueError):
        reg.rollback("m")


# ── Experiment tracker ───────────────────────────────────────────────────────


def test_tracker_run_lifecycle_and_history(tmp_path):
    t = [1000.0]
    tracker = ExperimentTracker(str(tmp_path), clock=lambda: t[0])

    r1 = tracker.start_run("train", {"model": "iforest"})
    tracker.log_metrics(r1, {"f1": 0.7})
    tracker.log_artifact(r1, "hello rapport", "rapport")
    tracker.end_run(r1, "completed")

    t[0] = 2000.0
    r2 = tracker.start_run("train", {"model": "iforest"})
    tracker.log_metrics(r2, {"f1": 0.8})
    tracker.end_run(r2, "completed")

    runs = tracker.list_runs("train")
    assert [r["run_id"] for r in runs] == [r2, r1]  # newest first
    assert runs[1]["metrics"] == {"f1": 0.7}
    assert runs[1]["status"] == "completed"
    assert runs[1]["artifacts"][0]["label"] == "rapport"

    hist = tracker.history("train")
    assert [h["metrics"]["f1"] for h in hist] == [0.7, 0.8]  # chronological

    assert tracker.list_runs("other") == []
    with pytest.raises(KeyError):
        tracker.log_metrics("nope", {})


def test_tracker_persists_across_reinstantiation(tmp_path):
    tracker = ExperimentTracker(str(tmp_path))
    r = tracker.start_run("eval", {})
    tracker.end_run(r, "completed", extra={"decision": "promoted"})

    tracker2 = ExperimentTracker(str(tmp_path))
    run = tracker2.get_run(r)
    assert run["status"] == "completed"
    assert run["extra"]["decision"] == "promoted"


# ── Retraining orchestrator ──────────────────────────────────────────────────


class FakeTrainer:
    """Trainer double: returns a fresh artifact whose metrics are scripted."""

    def __init__(self, tmp_path, crash=False):
        self.tmp_path = tmp_path
        self.crash = crash
        self.calls = 0

    def __call__(self, dataset_or_rows):
        self.calls += 1
        if self.crash:
            raise RuntimeError("boom entraînement")
        p = self.tmp_path / f"challenger-{self.calls}.joblib"
        p.write_text(f"artifact {self.calls}")
        return str(p), {"seed": self.calls}


def make_orchestrator(tmp_path, trainer, metrics, clock, config=None):
    cfg = config or MLOpsConfig(retrain_cooldown_s=600.0)
    registry = ModelRegistry(str(tmp_path / "registry"))
    tracker = ExperimentTracker(str(tmp_path / "runs"), clock=clock)
    versioning = DatasetVersioning(str(tmp_path / "datasets"))
    orch = RetrainingOrchestrator(
        config=cfg,
        registry=registry,
        tracker=tracker,
        trainer=trainer,
        evaluator=lambda path: dict(metrics[0]),
        clock=clock,
        versioning=versioning,
    )
    return orch, registry, tracker


def drift_report(drifted=True):
    from app.services.analytics.mlops.drift import DriftReport
    return DriftReport(kind="features", drifted=drifted, top_features=["speed_mps"] if drifted else [])


def test_orchestrator_skips_without_drift(tmp_path):
    t = [0.0]
    metrics = [{"f1": 0.9}]
    trainer = FakeTrainer(tmp_path)
    orch, registry, tracker = make_orchestrator(tmp_path, trainer, metrics, lambda: t[0])

    d = orch.maybe_retrain(drift_report(drifted=False), make_rows(30), "iforest")
    assert d.decision == "skipped: no drift"
    assert trainer.calls == 0
    assert registry.get_champion("iforest") is None
    run = tracker.get_run(d.run_id)
    assert run["status"] == "skipped"
    assert run["extra"]["decision"] == "skipped: no drift"


def test_orchestrator_promotes_first_and_better_challengers(tmp_path):
    t = [0.0]
    metrics = [{"f1": 0.70, "precision": 0.6}]
    trainer = FakeTrainer(tmp_path)
    orch, registry, tracker = make_orchestrator(tmp_path, trainer, metrics, lambda: t[0])

    # No champion yet → promoted.
    d1 = orch.maybe_retrain(drift_report(), make_rows(30, seed=1), "iforest")
    assert d1.decision == "promoted"
    assert d1.challenger_version == "v0001"
    assert d1.dataset_version is not None
    assert registry.get_champion("iforest")["version"] == "v0001"

    # Better challenger past cooldown → promoted again.
    t[0] = 1000.0
    metrics[0] = {"f1": 0.80, "precision": 0.7}
    d2 = orch.maybe_retrain(drift_report(), make_rows(30, seed=2), "iforest")
    assert d2.decision == "promoted"
    assert d2.champion_metric == pytest.approx(0.70)
    assert registry.get_champion("iforest")["version"] == "v0002"

    hist = tracker.history("retrain:iforest")
    assert len(hist) == 2 and hist[0]["metrics"]["f1"] == 0.70


def test_orchestrator_rejects_worse_challenger_keeps_champion(tmp_path):
    t = [0.0]
    metrics = [{"f1": 0.80}]
    trainer = FakeTrainer(tmp_path)
    orch, registry, tracker = make_orchestrator(tmp_path, trainer, metrics, lambda: t[0])
    orch.maybe_retrain(drift_report(), make_rows(30, seed=1), "iforest")

    # Not better by min_gain (0.80 → 0.81 < 0.80 + 0.02) → rejected.
    t[0] = 1000.0
    metrics[0] = {"f1": 0.81}
    d = orch.maybe_retrain(drift_report(), make_rows(30, seed=2), "iforest")
    assert d.decision == "rejected: worse"
    assert registry.get_champion("iforest")["version"] == "v0001"
    # Challenger is still registered for audit.
    assert [m["version"] for m in registry.list_versions("iforest")] == ["v0001", "v0002"]
    run = tracker.get_run(d.run_id)
    assert run["extra"]["decision"] == "rejected: worse"
    assert "conservé" in d.reason


def test_orchestrator_trainer_crash_yields_failed_decision(tmp_path):
    t = [0.0]
    orch, registry, tracker = make_orchestrator(
        tmp_path, FakeTrainer(tmp_path, crash=True), [{"f1": 0.9}], lambda: t[0]
    )
    d = orch.maybe_retrain(drift_report(), make_rows(30), "iforest")
    assert d.decision == "failed"
    assert "entraînement" in d.reason
    assert registry.get_champion("iforest") is None
    run = tracker.get_run(d.run_id)
    assert run["status"] == "failed"
    assert run["artifacts"][0]["label"] == "erreur"


def test_orchestrator_evaluator_crash_yields_failed_decision(tmp_path):
    t = [0.0]
    cfg = MLOpsConfig(retrain_cooldown_s=600.0)
    registry = ModelRegistry(str(tmp_path / "registry"))
    tracker = ExperimentTracker(str(tmp_path / "runs"), clock=lambda: t[0])

    def bad_evaluator(path):
        raise ValueError("boom évaluation")

    orch = RetrainingOrchestrator(
        config=cfg, registry=registry, tracker=tracker,
        trainer=FakeTrainer(tmp_path), evaluator=bad_evaluator, clock=lambda: t[0],
    )
    d = orch.maybe_retrain(drift_report(), make_rows(30), "iforest")
    assert d.decision == "failed"
    assert "évaluation" in d.reason


def test_orchestrator_cooldown_respected_with_fake_clock(tmp_path):
    t = [0.0]
    metrics = [{"f1": 0.70}]
    trainer = FakeTrainer(tmp_path)
    orch, registry, _ = make_orchestrator(
        tmp_path, trainer, metrics, lambda: t[0],
        config=MLOpsConfig(retrain_cooldown_s=600.0),
    )
    d1 = orch.maybe_retrain(drift_report(), make_rows(30, seed=1), "iforest")
    assert d1.decision == "promoted"

    # Still inside the 600 s cooldown → skipped, trainer NOT called again.
    t[0] = 599.0
    metrics[0] = {"f1": 0.99}
    d2 = orch.maybe_retrain(drift_report(), make_rows(30, seed=2), "iforest")
    assert d2.decision == "skipped: cooldown"
    assert trainer.calls == 1

    # Past the cooldown → attempt proceeds.
    t[0] = 601.0
    d3 = orch.maybe_retrain(drift_report(), make_rows(30, seed=2), "iforest")
    assert d3.decision == "promoted"
    assert trainer.calls == 2


def test_orchestrator_missing_monitored_metric_fails(tmp_path):
    t = [0.0]
    orch, _, _ = make_orchestrator(
        tmp_path, FakeTrainer(tmp_path), [{"accuracy": 0.9}], lambda: t[0]
    )
    d = orch.maybe_retrain(drift_report(), make_rows(30), "iforest")
    assert d.decision == "failed"
    assert "f1" in d.reason


# ── Global status report ─────────────────────────────────────────────────────


def test_build_mlops_status(tmp_path):
    mon = FeatureDriftMonitor(MLOpsConfig())
    mon.set_reference(make_rows(300, seed=1))
    mon.observe(make_rows(150, shift_col=0, shift=4.0, seed=2))

    registry = ModelRegistry(str(tmp_path / "registry"))
    v1 = registry.register(_artifact(tmp_path, "s"), "iforest", {"f1": 0.7})
    registry.promote("iforest", v1)

    tracker = ExperimentTracker(str(tmp_path / "runs"))
    r = tracker.start_run("retrain:iforest", {})
    tracker.end_run(r, "completed")

    status = build_mlops_status(
        monitors={"features": mon},
        registry=registry,
        tracker=tracker,
        model_names=["iforest", "lof"],
    )
    assert status["drift_detected"] is True
    assert status["drift"]["features"]["drifted"] is True
    assert status["champions"]["iforest"]["champion"]["version"] == v1
    assert status["champions"]["lof"]["champion"] is None
    assert len(status["recent_runs"]) == 1
    assert "Dérive" in status["message"]
