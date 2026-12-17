"""MLOps configuration — every threshold and knob in one frozen dataclass.

Design decisions:
  - a single immutable dataclass instead of scattered constants: the drift
    monitors, the retraining orchestrator and the future API endpoint must
    agree on the exact same numbers, and tests can build tuned instances
    without monkeypatching module globals.
  - defaults follow industry conventions: PSI 0.2 is the classic "significant
    shift" boundary (0.1-0.2 = moderate), KS 0.15 is a pragmatic two-sample
    distance for windows of 50-1000 rows, and a 2% minimum gain prevents
    champion churn on metric noise.
  - no import of app.config here — the caller (worker / router) reads the
    feature flags and environment and builds an MLOpsConfig explicitly, so
    this package stays a pure library.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class MLOpsConfig:
    """Thresholds and policy knobs for drift monitoring and auto-retraining."""

    # Feature drift: a feature is drifted when psi > psi_threshold OR
    # ks > ks_threshold on the reference-vs-current windows.
    psi_threshold: float = 0.2
    ks_threshold: float = 0.15

    # Prediction drift: PSI on the model score distribution.
    prediction_drift_threshold: float = 0.2

    # Concept drift: maximum tolerated drop of the rule/ML agreement rate
    # versus the reference window (0.1 = 10 points of agreement lost).
    concept_drift_threshold: float = 0.1

    # Minimum window sizes before any drift verdict is emitted — below these
    # the monitors report "insufficient data" and never flag drift.
    min_reference_size: int = 100
    min_current_size: int = 50

    # Promotion gate: challenger_metric >= champion_metric + min_gain_to_promote.
    min_gain_to_promote: float = 0.02

    # Metric compared between champion and challenger. Must be a key of the
    # metrics dict returned by the evaluator (see analytics/evaluation.py:
    # precision / recall / f1 / fpr).
    monitored_metric: str = "f1"

    # Minimum seconds between two retraining attempts for the same model.
    retrain_cooldown_s: float = 3600.0

    def as_dict(self) -> dict[str, float | int | str]:
        return asdict(self)
