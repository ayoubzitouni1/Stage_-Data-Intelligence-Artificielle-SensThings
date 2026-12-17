"""Localization accuracy evaluation against simulator ground truth.

Metrics: RMSE, mean error, CEP50/CEP95 (circular error probable — the radius
containing 50% / 95% of errors). Estimates are matched to truth samples by
timestamp; unmatched estimates are ignored (dead-reckoning frames still match
since the simulator emits truth for every frame).
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

from app.services.localization.interfaces import LocalizationEngine
from app.services.localization.models import PositionEstimate, SensorFrame

Truth = list[tuple[datetime, float, float]]


@dataclass
class AccuracyReport:
    n_estimates: int = 0
    n_matched: int = 0
    rmse_m: float = 0.0
    mean_error_m: float = 0.0
    cep50_m: float = 0.0
    cep95_m: float = 0.0
    max_error_m: float = 0.0
    coverage: float = 0.0  # matched estimates / truth samples
    errors_m: list[float] = field(default_factory=list, repr=False)

    def as_dict(self) -> dict:
        return {
            "n_estimates": self.n_estimates,
            "n_matched": self.n_matched,
            "rmse_m": round(self.rmse_m, 3),
            "mean_error_m": round(self.mean_error_m, 3),
            "cep50_m": round(self.cep50_m, 3),
            "cep95_m": round(self.cep95_m, 3),
            "max_error_m": round(self.max_error_m, 3),
            "coverage": round(self.coverage, 3),
        }


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    k = min(len(sorted_values) - 1, max(0, math.ceil(p * len(sorted_values)) - 1))
    return sorted_values[k]


def evaluate_estimates(estimates: list[PositionEstimate], truth: Truth) -> AccuracyReport:
    truth_by_ts = {t: (x, y) for t, x, y in truth}
    report = AccuracyReport(n_estimates=len(estimates))
    for e in estimates:
        gt = truth_by_ts.get(e.timestamp)
        if gt is None:
            continue
        err = math.hypot(e.position.x - gt[0], e.position.y - gt[1])
        report.errors_m.append(err)

    errs = report.errors_m
    report.n_matched = len(errs)
    report.coverage = len(errs) / len(truth) if truth else 0.0
    if errs:
        report.rmse_m = (sum(e * e for e in errs) / len(errs)) ** 0.5
        report.mean_error_m = sum(errs) / len(errs)
        s = sorted(errs)
        report.cep50_m = _percentile(s, 0.50)
        report.cep95_m = _percentile(s, 0.95)
        report.max_error_m = s[-1]
    return report


def evaluate_engine(
    engine: LocalizationEngine, frames: list[SensorFrame], truth: Truth
) -> AccuracyReport:
    """Run every frame through the engine and score the estimates."""
    estimates = [e for e in (engine.process(f) for f in frames) if e is not None]
    return evaluate_estimates(estimates, truth)
