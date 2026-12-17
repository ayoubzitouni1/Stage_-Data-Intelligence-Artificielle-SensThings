"""SHAP / LIME wrappers — optional, lazy, never a hard dependency.

Design decisions:
  - shap and lime are OPTIONAL. They are imported inside functions only; the
    module itself imports on a bare Python install. When a library is
    missing, `availability()` says so and `explain_one()` returns an
    ExplainerUnavailable result (available=False + French reason) instead of
    raising — the report builder then degrades to permutation/ablation
    attribution. This mirrors rule 3 of the V3 architecture: no ImportError,
    ever, at import time or call time.
  - Any RUNTIME failure inside the libraries is also converted into an
    ExplainerUnavailable result: these wrappers run on a worker; an
    explanation must never take the pipeline down.
  - Sample budgets are deliberately tiny (background capped, small
    nsamples): KernelSHAP/LIME cost grows with evaluations and this runs on
    a worker CPU next to the scoring path. The budget is a knob, not a
    hardcoded constant.
  - Both wrappers speak the platform contract: `score_fn` takes
    `list[list[float]]` rows in FEATURE_NAMES order and returns one [0,1]
    score per row (MLModel.score compatible); numpy conversion happens at
    the boundary, lazily.
"""

from dataclasses import dataclass, field
from typing import Callable, Sequence

from app.services.analytics.features import FEATURE_NAMES

ScoreFn = Callable[[list[list[float]]], list[float]]

_MAX_BACKGROUND = 25  # rows of background actually handed to shap/lime


@dataclass(frozen=True)
class Availability:
    available: bool
    reason: str | None = None


@dataclass(frozen=True)
class FeatureContribution:
    """Signed local contribution of one feature to one score."""

    feature: str
    value: float
    contribution: float


@dataclass(frozen=True)
class LocalExplanation:
    """Successful local attribution for a single sample."""

    method: str
    contributions: list[FeatureContribution]
    available: bool = True
    reason: str | None = None


@dataclass(frozen=True)
class ExplainerUnavailable:
    """Degraded result: the requested explainer could not run."""

    method: str
    reason: str
    available: bool = False
    contributions: list[FeatureContribution] = field(default_factory=list)


def _clean_matrix(X: Sequence[Sequence[float]]) -> list[list[float]]:
    return [[float(v) for v in row] for row in X]


class ShapExplainer:
    """KernelSHAP over an arbitrary score_fn (model-agnostic)."""

    method = "shap"

    @classmethod
    def availability(cls) -> Availability:
        try:
            import shap  # noqa: F401  (lazy, optional)
        except Exception as exc:  # ImportError or a broken install
            return Availability(False, f"bibliothèque shap indisponible: {exc}")
        return Availability(True)

    @classmethod
    def explain_one(
        cls,
        score_fn: ScoreFn,
        x: Sequence[float],
        X_background: Sequence[Sequence[float]],
        feature_names: Sequence[str] = FEATURE_NAMES,
        max_evals: int = 100,
    ) -> LocalExplanation | ExplainerUnavailable:
        avail = cls.availability()
        if not avail.available:
            return ExplainerUnavailable(cls.method, avail.reason or "shap indisponible")
        try:
            import numpy as np  # lazy — heavy deps stay out of import time
            import shap

            background = np.asarray(
                _clean_matrix(X_background)[:_MAX_BACKGROUND], dtype=float
            )
            xv = [float(v) for v in x]

            def f(matrix) -> "np.ndarray":
                rows = [[float(v) for v in row] for row in matrix]
                return np.asarray(score_fn(rows), dtype=float)

            explainer = shap.KernelExplainer(f, background)
            shap_values = explainer.shap_values(
                np.asarray([xv], dtype=float), nsamples=max_evals, silent=True
            )
            values = np.asarray(shap_values, dtype=float).reshape(-1)
            contributions = [
                FeatureContribution(feature=n, value=v, contribution=float(c))
                for n, v, c in zip(feature_names, xv, values)
            ]
            return LocalExplanation(method=cls.method, contributions=contributions)
        except Exception as exc:  # never crash the caller
            return ExplainerUnavailable(cls.method, f"échec du calcul SHAP: {exc}")


class LimeExplainer:
    """LIME tabular (regression mode on the anomaly score)."""

    method = "lime"

    @classmethod
    def availability(cls) -> Availability:
        try:
            import lime  # noqa: F401  (lazy, optional)
            import lime.lime_tabular  # noqa: F401
        except Exception as exc:
            return Availability(False, f"bibliothèque lime indisponible: {exc}")
        return Availability(True)

    @classmethod
    def explain_one(
        cls,
        score_fn: ScoreFn,
        x: Sequence[float],
        X_background: Sequence[Sequence[float]],
        feature_names: Sequence[str] = FEATURE_NAMES,
        samples: int = 200,
    ) -> LocalExplanation | ExplainerUnavailable:
        avail = cls.availability()
        if not avail.available:
            return ExplainerUnavailable(cls.method, avail.reason or "lime indisponible")
        try:
            import numpy as np
            from lime.lime_tabular import LimeTabularExplainer

            background = np.asarray(
                _clean_matrix(X_background)[:_MAX_BACKGROUND], dtype=float
            )
            xv = [float(v) for v in x]
            names = list(feature_names)

            def f(matrix) -> "np.ndarray":
                rows = [[float(v) for v in row] for row in matrix]
                return np.asarray(score_fn(rows), dtype=float)

            explainer = LimeTabularExplainer(
                background,
                feature_names=names,
                mode="regression",
                discretize_continuous=False,
                random_state=42,
            )
            explanation = explainer.explain_instance(
                np.asarray(xv, dtype=float),
                f,
                num_features=len(names),
                num_samples=samples,
            )
            # as_map() is keyed by label; regression mode has exactly one.
            weights: dict[int, float] = dict(next(iter(explanation.as_map().values())))
            contributions = [
                FeatureContribution(
                    feature=n, value=xv[j], contribution=float(weights.get(j, 0.0))
                )
                for j, n in enumerate(names)
            ]
            return LocalExplanation(method=cls.method, contributions=contributions)
        except Exception as exc:
            return ExplainerUnavailable(cls.method, f"échec du calcul LIME: {exc}")
