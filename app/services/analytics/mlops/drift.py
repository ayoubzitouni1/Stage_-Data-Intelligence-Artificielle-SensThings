"""Drift detection — PSI and KS statistics plus three monitors, pure stdlib.

Design decisions:
  - PSI with quantile-based binning on the REFERENCE distribution: equal-width
    bins are dominated by outliers on heavy-tailed features (gap_s,
    stillness_s); quantile edges guarantee every reference bin holds ~1/bins
    of the mass, so the statistic reacts to shape changes, not to range.
    Proportions are epsilon-floored so empty bins never produce log(0)/inf.
  - two-sample KS as the max distance between empirical CDFs: rank-based,
    scale-free, and it catches shifts that PSI misses on (near-)constant
    reference columns where quantile edges collapse into a single bin.
  - three monitors on the three failure modes of a deployed detector:
    FeatureDriftMonitor (the world changed — input columns), Prediction-
    DriftMonitor (the model's output distribution changed), Concept-
    DriftMonitor (rules and ML stopped agreeing — the LABEL relation moved).
  - every monitor returns the same DriftReport dataclass so the retraining
    orchestrator and the status endpoint consume one shape.
  - no numpy/scipy: windows are hundreds of rows, O(n log n) sorting in pure
    Python is instantaneous, and the worker image stays dependency-free.

French strings are user-facing report messages; code and keys are English.
"""

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Sequence

from app.services.analytics.features import FEATURE_NAMES
from app.services.analytics.mlops.config import MLOpsConfig

_EPS = 1e-4  # proportion floor for PSI smoothing


# ── Statistics (from scratch) ────────────────────────────────────────────────


def _quantile_edges(sorted_ref: list[float], bins: int) -> list[float]:
    """Interior bin edges at the i/bins quantiles of the reference (deduped)."""
    n = len(sorted_ref)
    edges: list[float] = []
    for i in range(1, bins):
        # Nearest-rank quantile — deterministic, no interpolation needed.
        idx = min(n - 1, max(0, round(i * n / bins) - 1))
        edges.append(sorted_ref[idx])
    # Deduplicate while preserving order (constant stretches collapse bins).
    out: list[float] = []
    for e in edges:
        if not out or e > out[-1]:
            out.append(e)
    return out


def psi(reference: Sequence[float], current: Sequence[float], bins: int = 10) -> float:
    """Population Stability Index between two samples.

    PSI = sum_i (p_ref_i - p_cur_i) * ln(p_ref_i / p_cur_i) over quantile bins
    derived from `reference`. Proportions are floored at epsilon so empty bins
    contribute a large-but-finite penalty. 0 = identical, >0.2 = major shift.
    """
    ref = sorted(float(v) for v in reference)
    cur = [float(v) for v in current]
    if not ref or not cur:
        return 0.0
    edges = _quantile_edges(ref, bins)
    n_bins = len(edges) + 1

    def proportions(values: Sequence[float], total: int) -> list[float]:
        counts = [0] * n_bins
        for v in values:
            counts[bisect_right(edges, v)] += 1
        return [max(c / total, _EPS) for c in counts]

    p_ref = proportions(ref, len(ref))
    p_cur = proportions(cur, len(cur))
    return sum((r - c) * math.log(r / c) for r, c in zip(p_ref, p_cur))


def ks_statistic(reference: Sequence[float], current: Sequence[float]) -> float:
    """Two-sample Kolmogorov-Smirnov statistic: max |F_ref(x) - F_cur(x)|.

    Empirical CDFs evaluated at every pooled sample point. Always in [0, 1]:
    0 = indistinguishable, 1 = fully disjoint supports.
    """
    ref = sorted(float(v) for v in reference)
    cur = sorted(float(v) for v in current)
    if not ref or not cur:
        return 0.0
    n_ref, n_cur = len(ref), len(cur)
    d = 0.0
    for x in set(ref) | set(cur):
        f_ref = bisect_right(ref, x) / n_ref
        f_cur = bisect_right(cur, x) / n_cur
        d = max(d, abs(f_ref - f_cur))
    return min(1.0, d)


# ── Report shape shared by all monitors ──────────────────────────────────────


@dataclass
class DriftReport:
    """Uniform verdict emitted by every monitor."""

    kind: str  # "features" | "predictions" | "concept"
    drifted: bool
    details: dict[str, Any] = field(default_factory=dict)
    top_features: list[str] = field(default_factory=list)
    message: str = ""  # French, user-facing
    reference_size: int = 0
    current_size: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "drifted": self.drifted,
            "details": self.details,
            "top_features": list(self.top_features),
            "message": self.message,
            "reference_size": self.reference_size,
            "current_size": self.current_size,
        }


def _insufficient(kind: str, ref_n: int, cur_n: int) -> DriftReport:
    return DriftReport(
        kind=kind,
        drifted=False,
        message=(
            f"Données insuffisantes pour évaluer la dérive "
            f"(référence: {ref_n} lignes, fenêtre courante: {cur_n} lignes)."
        ),
        reference_size=ref_n,
        current_size=cur_n,
    )


# ── Monitors ─────────────────────────────────────────────────────────────────


class FeatureDriftMonitor:
    """Per-column PSI/KS between a frozen reference window and a live window.

    Rows are FeatureVector.as_list() outputs — values in FEATURE_NAMES order.
    """

    def __init__(self, config: MLOpsConfig | None = None):
        self.config = config or MLOpsConfig()
        self._reference: list[list[float]] = []  # column-major
        self._current: list[list[float]] = []  # column-major
        self.feature_names: list[str] = list(FEATURE_NAMES)

    def set_reference(self, rows: Sequence[Sequence[float]]) -> None:
        """Freeze the reference window (typically the training dataset)."""
        self._reference = self._columns(rows)

    def observe(self, rows: Sequence[Sequence[float]]) -> None:
        """Append live rows to the current window."""
        cols = self._columns(rows)
        if not self._current:
            self._current = cols
        else:
            for col, new in zip(self._current, cols):
                col.extend(new)

    def clear_current(self) -> None:
        """Reset the live window (e.g. after a retraining cycle)."""
        self._current = []

    def _columns(self, rows: Sequence[Sequence[float]]) -> list[list[float]]:
        n = len(self.feature_names)
        cols: list[list[float]] = [[] for _ in range(n)]
        for row in rows:
            if len(row) != n:
                raise ValueError(
                    f"Ligne de {len(row)} valeurs, {n} attendues (ordre FEATURE_NAMES)."
                )
            for i, v in enumerate(row):
                cols[i].append(float(v))
        return cols

    def report(self) -> DriftReport:
        ref_n = len(self._reference[0]) if self._reference else 0
        cur_n = len(self._current[0]) if self._current else 0
        if ref_n < self.config.min_reference_size or cur_n < self.config.min_current_size:
            return _insufficient("features", ref_n, cur_n)

        details: dict[str, dict[str, float | bool]] = {}
        drifting: list[tuple[float, str]] = []
        for name, ref_col, cur_col in zip(self.feature_names, self._reference, self._current):
            p = psi(ref_col, cur_col)
            k = ks_statistic(ref_col, cur_col)
            flagged = p > self.config.psi_threshold or k > self.config.ks_threshold
            details[name] = {"psi": round(p, 4), "ks": round(k, 4), "drifted": flagged}
            if flagged:
                # Severity = how far past its threshold each statistic went.
                severity = max(p / self.config.psi_threshold, k / self.config.ks_threshold)
                drifting.append((severity, name))

        drifting.sort(reverse=True)
        top = [name for _, name in drifting[:5]]
        drifted = bool(drifting)
        message = (
            f"Dérive détectée sur {len(drifting)} caractéristique(s): {', '.join(top)}."
            if drifted
            else "Aucune dérive de caractéristiques détectée."
        )
        return DriftReport(
            kind="features",
            drifted=drifted,
            details=details,
            top_features=top,
            message=message,
            reference_size=ref_n,
            current_size=cur_n,
        )


class PredictionDriftMonitor:
    """PSI/KS on the model score distribution ([0,1] anomaly scores).

    A score-distribution shift with unchanged inputs usually means the model
    is being asked about a regime it was not calibrated on.
    """

    def __init__(self, config: MLOpsConfig | None = None):
        self.config = config or MLOpsConfig()
        self._reference: list[float] = []
        self._current: list[float] = []

    def set_reference(self, scores: Sequence[float]) -> None:
        self._reference = [float(s) for s in scores]

    def observe(self, scores: Sequence[float]) -> None:
        self._current.extend(float(s) for s in scores)

    def clear_current(self) -> None:
        self._current = []

    def report(self) -> DriftReport:
        ref_n, cur_n = len(self._reference), len(self._current)
        if ref_n < self.config.min_reference_size or cur_n < self.config.min_current_size:
            return _insufficient("predictions", ref_n, cur_n)
        p = psi(self._reference, self._current)
        k = ks_statistic(self._reference, self._current)
        drifted = p > self.config.prediction_drift_threshold or k > self.config.ks_threshold
        message = (
            f"Dérive des prédictions détectée (PSI={p:.3f}, KS={k:.3f})."
            if drifted
            else "Distribution des scores stable."
        )
        return DriftReport(
            kind="predictions",
            drifted=drifted,
            details={"psi": round(p, 4), "ks": round(k, 4)},
            message=message,
            reference_size=ref_n,
            current_size=cur_n,
        )


class ConceptDriftMonitor:
    """Agreement drift between rule-based labels and ML flags.

    Without ground truth in production, the rule engine is the best available
    proxy: when the historical rule/ML agreement rate drops beyond the
    threshold, the RELATION between inputs and the anomaly concept has moved
    — the classic trigger for retraining rather than recalibration.
    """

    def __init__(self, config: MLOpsConfig | None = None):
        self.config = config or MLOpsConfig()
        self._reference: list[tuple[int, int]] = []
        self._current: list[tuple[int, int]] = []

    @staticmethod
    def _pairs(rule_labels: Sequence[int], ml_flags: Sequence[int]) -> list[tuple[int, int]]:
        if len(rule_labels) != len(ml_flags):
            raise ValueError("rule_labels et ml_flags doivent avoir la même longueur.")
        return [(1 if r else 0, 1 if m else 0) for r, m in zip(rule_labels, ml_flags)]

    def set_reference(self, rule_labels: Sequence[int], ml_flags: Sequence[int]) -> None:
        self._reference = self._pairs(rule_labels, ml_flags)

    def observe(self, rule_labels: Sequence[int], ml_flags: Sequence[int]) -> None:
        self._current.extend(self._pairs(rule_labels, ml_flags))

    def clear_current(self) -> None:
        self._current = []

    @staticmethod
    def _agreement(pairs: list[tuple[int, int]]) -> float:
        return sum(1 for r, m in pairs if r == m) / len(pairs)

    def report(self) -> DriftReport:
        ref_n, cur_n = len(self._reference), len(self._current)
        if ref_n < self.config.min_reference_size or cur_n < self.config.min_current_size:
            return _insufficient("concept", ref_n, cur_n)
        ref_agree = self._agreement(self._reference)
        cur_agree = self._agreement(self._current)
        drop = ref_agree - cur_agree
        drifted = drop > self.config.concept_drift_threshold
        message = (
            f"Dérive conceptuelle: accord règles/ML passé de {ref_agree:.0%} à {cur_agree:.0%}."
            if drifted
            else f"Accord règles/ML stable ({cur_agree:.0%})."
        )
        return DriftReport(
            kind="concept",
            drifted=drifted,
            details={
                "reference_agreement": round(ref_agree, 4),
                "current_agreement": round(cur_agree, 4),
                "agreement_drop": round(drop, 4),
            },
            message=message,
            reference_size=ref_n,
            current_size=cur_n,
        )
