"""Feature importance — which features drive the model's scores GLOBALLY?

Design decisions:
  - Permutation importance over model retraining: it treats the model as a
    black box (any `score_fn(list[list[float]]) -> list[float]` works — an
    MLModel.score bound method, the LSTM predictor, a stub in tests) and
    measures how much the scores move when one feature column is shuffled.
    Shuffling breaks the feature↔score relationship while preserving the
    column's marginal distribution — the honest "what if the model could not
    use this feature" question, without refitting anything.
  - importance = mean |Δscore| across the background set, averaged over
    n_repeats independent shuffles; std over the repeats quantifies the
    estimate's own stability. Results are sorted descending.
  - Pure stdlib: `random.Random(seed)` for shuffles (deterministic — same
    seed + same background = identical output, a hard requirement for tests
    and for comparing model versions in MLOps), `statistics` for moments.
    No numpy needed at all here.
  - `global_importance_from_model` first looks for an estimator-native
    `feature_importances_` (tree ensembles expose it) through guarded
    getattr chains — never assuming the `_pipeline`/`named_steps` internals
    exist — and falls back to permutation importance otherwise.
"""

import random
import statistics
from dataclasses import dataclass
from typing import Callable, Sequence

from app.services.analytics.features import FEATURE_NAMES

ScoreFn = Callable[[list[list[float]]], list[float]]


@dataclass(frozen=True)
class FeatureImportanceResult:
    """Global importance of one feature: mean |Δscore| under shuffling."""

    feature: str
    importance: float
    std: float


class PermutationImportance:
    """Model-agnostic global feature importance via column shuffling.

    Args:
        score_fn: batch scoring callable, rows in FEATURE_NAMES order.
        feature_names: column names matching the rows' layout.
        n_repeats: independent shuffles per feature (mean/std over repeats).
        seed: RNG seed — same seed + same data = identical results.
    """

    def __init__(
        self,
        score_fn: ScoreFn,
        feature_names: Sequence[str] = FEATURE_NAMES,
        n_repeats: int = 5,
        seed: int = 42,
    ) -> None:
        self.score_fn = score_fn
        self.feature_names = list(feature_names)
        self.n_repeats = max(1, int(n_repeats))
        self.seed = seed

    def compute(self, X_background: Sequence[Sequence[float]]) -> list[FeatureImportanceResult]:
        """Importance of every feature over the background set, sorted desc."""
        X = [[float(v) for v in row] for row in X_background]
        if len(X) < 2:
            raise ValueError("importance par permutation: au moins 2 lignes de contexte requises")
        n_cols = len(self.feature_names)
        for row in X:
            if len(row) != n_cols:
                raise ValueError(
                    f"importance par permutation: ligne de {len(row)} valeurs, "
                    f"{n_cols} attendues ({n_cols} features)"
                )

        base = [float(s) for s in self.score_fn(X)]
        rng = random.Random(self.seed)
        results: list[FeatureImportanceResult] = []

        for j, name in enumerate(self.feature_names):
            deltas: list[float] = []
            for _ in range(self.n_repeats):
                col = [row[j] for row in X]
                rng.shuffle(col)
                X_perm = [row[:j] + [v] + row[j + 1 :] for row, v in zip(X, col)]
                scores = self.score_fn(X_perm)
                deltas.append(
                    statistics.fmean(abs(float(s) - b) for s, b in zip(scores, base))
                )
            results.append(
                FeatureImportanceResult(
                    feature=name,
                    importance=statistics.fmean(deltas),
                    std=statistics.pstdev(deltas) if len(deltas) > 1 else 0.0,
                )
            )

        results.sort(key=lambda r: -r.importance)
        return results


def global_importance_from_model(
    model: object,
    X_background: Sequence[Sequence[float]] | None = None,
    n_repeats: int = 5,
    seed: int = 42,
) -> list[FeatureImportanceResult]:
    """Global importance for an MLModel-like object.

    Prefers the estimator's own `feature_importances_` when the fitted
    pipeline exposes it (e.g. tree ensembles); every attribute access is
    guarded because `_pipeline`/`named_steps` are private sklearn details.
    Otherwise falls back to permutation importance on `model.score`, which
    then requires a background sample.
    """
    feature_names = list(getattr(model, "feature_names", None) or FEATURE_NAMES)

    pipeline = getattr(model, "_pipeline", None)
    named_steps = getattr(pipeline, "named_steps", None)
    estimator = None
    if named_steps is not None:
        get = getattr(named_steps, "get", None)
        if callable(get):
            estimator = get("model")
    native = getattr(estimator, "feature_importances_", None)
    if native is not None:
        values = [float(v) for v in native]
        if len(values) == len(feature_names):
            results = [
                FeatureImportanceResult(feature=n, importance=v, std=0.0)
                for n, v in zip(feature_names, values)
            ]
            results.sort(key=lambda r: -r.importance)
            return results

    score_fn = getattr(model, "score", None)
    if not callable(score_fn):
        raise ValueError(
            "importance globale: le modèle n'expose ni feature_importances_ ni score()"
        )
    if X_background is None:
        raise ValueError(
            "importance globale: X_background requis pour le repli par permutation"
        )
    return PermutationImportance(
        score_fn, feature_names=feature_names, n_repeats=n_repeats, seed=seed
    ).compute(X_background)
