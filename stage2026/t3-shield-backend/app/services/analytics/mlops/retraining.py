"""Auto-retraining orchestrator — drift in, auditable decision out.

Design decisions:
  - trainer and evaluator are INJECTED callables, not imports: the
    orchestrator never touches sklearn/joblib, so the whole decision flow is
    testable with fakes, and wiring the real pipeline is one lambda around
    analytics/ml/train.py + analytics/evaluation.evaluate_model.
  - "deploy only if better" is enforced structurally: promotion happens in
    exactly one code path, guarded by challenger >= champion + min_gain.
    A challenger that loses is still registered (audit trail) but the
    champion pointer does not move.
  - every call — including skips — produces a tracker run with the decision,
    so the history answers "why did nothing happen last night?" as well as
    "why was v0007 promoted?".
  - maybe_retrain never raises: a crashing trainer or evaluator yields a
    "failed" decision recorded in the run. A monitoring loop must survive a
    broken training script.
  - the clock is injected (default time.time) so cooldown behaviour is
    deterministic under test.

Decision strings (stable API for the future endpoint):
  "promoted" | "rejected: worse" | "skipped: no drift" | "skipped: cooldown"
  | "failed"
"""

import logging
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from app.services.analytics.mlops.config import MLOpsConfig
from app.services.analytics.mlops.drift import DriftReport
from app.services.analytics.mlops.registry import ModelRegistry
from app.services.analytics.mlops.tracking import ExperimentTracker
from app.services.analytics.mlops.versioning import DatasetVersioning

logger = logging.getLogger(__name__)

# trainer(dataset_version_id | rows) -> (artifact_path, params)
Trainer = Callable[[Any], tuple[str, dict[str, Any]]]
# evaluator(artifact_path) -> metrics dict (evaluation.py shape: f1, precision, ...)
Evaluator = Callable[[str], dict[str, float]]


@dataclass
class RetrainDecision:
    """Outcome of one maybe_retrain() cycle."""

    decision: str
    reason: str  # French, user-facing
    model_name: str
    challenger_version: str | None = None
    challenger_metrics: dict[str, float] = field(default_factory=dict)
    champion_metric: float | None = None
    dataset_version: str | None = None
    run_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "model_name": self.model_name,
            "challenger_version": self.challenger_version,
            "challenger_metrics": dict(self.challenger_metrics),
            "champion_metric": self.champion_metric,
            "dataset_version": self.dataset_version,
            "run_id": self.run_id,
        }


class RetrainingOrchestrator:
    """Drift report → (cooldown) → snapshot → train → evaluate → gate → decide."""

    def __init__(
        self,
        config: MLOpsConfig,
        registry: ModelRegistry,
        tracker: ExperimentTracker,
        trainer: Trainer,
        evaluator: Evaluator,
        clock: Callable[[], float] = time.time,
        versioning: DatasetVersioning | None = None,
    ):
        self.config = config
        self.registry = registry
        self.tracker = tracker
        self.trainer = trainer
        self.evaluator = evaluator
        self.clock = clock
        self.versioning = versioning
        self._last_attempt: dict[str, float] = {}  # model name → clock() of last attempt

    def maybe_retrain(
        self,
        drift_report: DriftReport,
        rows: Sequence[Sequence[float]],
        model_name: str,
    ) -> RetrainDecision:
        """Run one decision cycle. Never raises."""
        now = self.clock()
        run_id = self.tracker.start_run(
            f"retrain:{model_name}",
            params={
                "model_name": model_name,
                "drift_kind": drift_report.kind,
                "drifted": drift_report.drifted,
                "top_features": list(drift_report.top_features),
                "rows": len(rows),
            },
        )

        # 1. Drift gate.
        if not drift_report.drifted:
            return self._finish(
                run_id, "skipped",
                RetrainDecision(
                    decision="skipped: no drift",
                    reason="Aucune dérive détectée — ré-entraînement inutile.",
                    model_name=model_name,
                    run_id=run_id,
                ),
            )

        # 2. Cooldown gate.
        last = self._last_attempt.get(model_name)
        if last is not None and (now - last) < self.config.retrain_cooldown_s:
            remaining = self.config.retrain_cooldown_s - (now - last)
            return self._finish(
                run_id, "skipped",
                RetrainDecision(
                    decision="skipped: cooldown",
                    reason=(
                        f"Dérive détectée mais période de refroidissement active "
                        f"(encore {remaining:.0f}s)."
                    ),
                    model_name=model_name,
                    run_id=run_id,
                ),
            )
        self._last_attempt[model_name] = now

        # 3. Snapshot the training dataset (lineage).
        dataset_version: str | None = None
        if self.versioning is not None:
            try:
                dataset_version = self.versioning.snapshot(
                    rows, metadata={"model_name": model_name, "trigger": drift_report.kind}
                )
            except Exception:
                return self._failed(run_id, model_name, "snapshot du dataset", None)

        # 4. Train the challenger.
        try:
            artifact_path, params = self.trainer(dataset_version if dataset_version else list(rows))
        except Exception:
            return self._failed(run_id, model_name, "entraînement du challenger", dataset_version)

        # 5. Evaluate the challenger.
        try:
            metrics = dict(self.evaluator(artifact_path))
        except Exception:
            return self._failed(run_id, model_name, "évaluation du challenger", dataset_version)
        self.tracker.log_metrics(run_id, metrics)

        metric_name = self.config.monitored_metric
        challenger_metric = metrics.get(metric_name)
        if not isinstance(challenger_metric, (int, float)):
            return self._failed(
                run_id, model_name,
                f"métrique surveillée '{metric_name}' absente des résultats", dataset_version,
            )

        # 6. Register the challenger (audit trail, promoted or not).
        try:
            challenger_version = self.registry.register(
                artifact_path, model_name, metrics,
                params=params, dataset_version=dataset_version, tags=["challenger"],
            )
        except Exception:
            return self._failed(run_id, model_name, "enregistrement du challenger", dataset_version)

        # 7. Champion gate: promote iff strictly better by min_gain (or no champion).
        champion = self.registry.get_champion(model_name)
        champion_metric = champion["metrics"].get(metric_name) if champion else None
        promote = (
            champion is None
            or not isinstance(champion_metric, (int, float))
            or challenger_metric >= champion_metric + self.config.min_gain_to_promote
        )
        if promote:
            self.registry.promote(model_name, challenger_version)
            decision = RetrainDecision(
                decision="promoted",
                reason=(
                    f"Challenger {challenger_version} promu: {metric_name}="
                    f"{challenger_metric:.3f}"
                    + (
                        f" ≥ champion {champion_metric:.3f} + gain minimal "
                        f"{self.config.min_gain_to_promote:.3f}."
                        if isinstance(champion_metric, (int, float))
                        else " (aucun champion existant)."
                    )
                ),
                model_name=model_name,
                challenger_version=challenger_version,
                challenger_metrics=metrics,
                champion_metric=champion_metric if isinstance(champion_metric, (int, float)) else None,
                dataset_version=dataset_version,
                run_id=run_id,
            )
            return self._finish(run_id, "completed", decision)

        decision = RetrainDecision(
            decision="rejected: worse",
            reason=(
                f"Challenger rejeté: {metric_name}={challenger_metric:.3f} < "
                f"champion {champion_metric:.3f} + gain minimal "
                f"{self.config.min_gain_to_promote:.3f} — le champion est conservé."
            ),
            model_name=model_name,
            challenger_version=challenger_version,
            challenger_metrics=metrics,
            champion_metric=champion_metric,
            dataset_version=dataset_version,
            run_id=run_id,
        )
        return self._finish(run_id, "completed", decision)

    # ── Internals ──

    def _finish(self, run_id: str, status: str, decision: RetrainDecision) -> RetrainDecision:
        try:
            self.tracker.end_run(run_id, status, extra=decision.as_dict())
        except Exception:
            logger.exception("Tracker end_run failed for %s", run_id)
        logger.info("Retraining %s → %s (%s)", decision.model_name, decision.decision, decision.reason)
        return decision

    def _failed(
        self,
        run_id: str,
        model_name: str,
        step: str,
        dataset_version: str | None,
    ) -> RetrainDecision:
        trace = traceback.format_exc()
        try:
            self.tracker.log_artifact(run_id, trace, "erreur")
        except Exception:
            logger.exception("Tracker log_artifact failed for %s", run_id)
        logger.error("Retraining %s failed at step '%s':\n%s", model_name, step, trace)
        return self._finish(
            run_id, "failed",
            RetrainDecision(
                decision="failed",
                reason=f"Échec du ré-entraînement à l'étape: {step}.",
                model_name=model_name,
                dataset_version=dataset_version,
                run_id=run_id,
            ),
        )
