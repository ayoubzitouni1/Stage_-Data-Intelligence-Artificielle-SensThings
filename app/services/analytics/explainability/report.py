"""Advanced explanation report — the V3 layer ON TOP of the V2 Explainer.

Design decisions:
  - EXTENDS, never replaces: the V2 `Explanation` (rule evidence + profile
    z-scores) remains the primary, always-available narrative. When one is
    passed in, its factors become the leading `why` lines and its
    anomaly/rule identifiers become the report's context. The V3 report
    adds what V2 cannot: signed per-feature contributions to the MODEL
    score, the method that produced them, and a confidence heuristic.
  - Degradation ladder for `method="auto"`: SHAP if importable, else
    permutation/ablation. SHAP/LIME failures NEVER propagate — the builder
    silently falls back and labels the report with the method that actually
    ran (`method` is always truthful, so a supervisor knows whether the
    attribution is Shapley-grade or an ablation estimate).
  - The permutation-path LOCAL attribution is single-sample ablation:
    contribution_j = score(x) − score(x with feature j replaced by the
    background mean). Signed, model-agnostic, exactly ONE batched score_fn
    call for all features — cheap enough for the worker hot path. It is the
    local counterpart of importance.PermutationImportance (global).
  - User-facing strings (why/how/directions) are French; code is English —
    platform rule 7.
  - Pydantic models (like V2's Explanation) so API serialization, equality
    and JSON round-trips come for free.
"""

import statistics
from datetime import datetime, timezone
from typing import Callable, Literal, Sequence

from pydantic import BaseModel, Field

from app.services.analytics.explain import FEATURE_LABELS, Explanation
from app.services.analytics.features import FEATURE_NAMES, FeatureVector
from app.services.analytics.explainability.confidence import model_confidence
from app.services.analytics.explainability.shap_lime import (
    FeatureContribution,
    LimeExplainer,
    ShapExplainer,
)

ScoreFn = Callable[[list[list[float]]], list[float]]

Method = Literal["shap", "lime", "permutation"]

_DIRECTION_EPS = 1e-9
_TOP_WHY = 3  # top contributions phrased into `why`
_HOW_FR: dict[str, str] = {
    "shap": (
        "Contributions calculées par SHAP (KernelExplainer) : chaque valeur est "
        "la part de Shapley de la caractéristique dans l'écart entre le score de "
        "cet évènement et le score moyen de référence."
    ),
    "lime": (
        "Contributions estimées par LIME : un modèle linéaire local est ajusté "
        "autour de cet évènement ; les poids indiquent l'influence de chaque "
        "caractéristique sur le score."
    ),
    "permutation": (
        "Contributions estimées par ablation : chaque caractéristique est "
        "remplacée par sa valeur moyenne de référence et l'écart de score "
        "mesuré. Méthode sans dépendance externe (repli si SHAP/LIME absents)."
    ),
}


class Contribution(BaseModel):
    """Signed contribution of one feature to the model score of one event."""

    feature: str
    value: float
    contribution: float
    direction: Literal["hausse", "baisse", "neutre"]


class AdvancedExplanation(BaseModel):
    """V3 explanation report — composes with (never replaces) the V2 one."""

    device_id: str
    anomaly_id: str | None = None
    rule_id: str | None = None
    v2_summary: str | None = None
    score: float = Field(ge=0.0, le=1.0)
    why: list[str] = []
    how: str
    contributions: list[Contribution] = []
    model_confidence: float = Field(ge=0.0, le=1.0)
    method: Method
    generated_at: datetime


def _direction(c: float) -> Literal["hausse", "baisse", "neutre"]:
    if c > _DIRECTION_EPS:
        return "hausse"
    if c < -_DIRECTION_EPS:
        return "baisse"
    return "neutre"


def _ablation_contributions(
    score_fn: ScoreFn,
    xs: list[float],
    X_background: Sequence[Sequence[float]],
    feature_names: Sequence[str],
    score: float,
) -> list[FeatureContribution]:
    """contribution_j = score(x) − score(x with x_j ← background mean_j).

    All ablated rows are scored in a single batched call. Ablated scores are
    clamped to [0,1] exactly like the reference score — contributions must
    compare like with like under the platform's score convention.
    """
    X = [[float(v) for v in row] for row in X_background]
    means = [statistics.fmean(row[j] for row in X) for j in range(len(feature_names))]
    ablated = [xs[:j] + [means[j]] + xs[j + 1 :] for j in range(len(feature_names))]
    scores = [max(0.0, min(1.0, float(s))) for s in score_fn(ablated)]
    return [
        FeatureContribution(feature=n, value=xs[j], contribution=score - scores[j])
        for j, n in enumerate(feature_names)
    ]


def _why_lines(contributions: list[Contribution]) -> list[str]:
    """French phrasing of the strongest contributions, for supervisors."""
    ranked = sorted(
        (c for c in contributions if c.direction != "neutre"),
        key=lambda c: -abs(c.contribution),
    )
    lines: list[str] = []
    for c in ranked[:_TOP_WHY]:
        label = FEATURE_LABELS.get(c.feature, c.feature)
        if c.direction == "hausse":
            lines.append(
                f"{label} = {c.value:g} pousse le score d'anomalie à la hausse "
                f"(+{c.contribution:.3f})"
            )
        else:
            lines.append(
                f"{label} = {c.value:g} tire le score d'anomalie à la baisse "
                f"({c.contribution:.3f})"
            )
    return lines


def build_report(
    score_fn: ScoreFn,
    x: FeatureVector,
    X_background: Sequence[Sequence[float]],
    method: Literal["auto", "shap", "lime", "permutation"] = "auto",
    v2_explanation: Explanation | None = None,
    feature_names: Sequence[str] = FEATURE_NAMES,
    threshold: float = 0.97,
    seed: int = 42,
    max_evals: int = 100,
) -> AdvancedExplanation:
    """Build the V3 report for one FeatureVector against one model score_fn.

    method="auto" → SHAP when importable, else permutation/ablation. An
    explicitly requested but unavailable/failing SHAP or LIME also degrades
    to permutation — `method` on the result always names what actually ran.
    """
    names = list(feature_names)
    xs = [float(v) for v in x.as_list()]
    score = max(0.0, min(1.0, float(score_fn([xs])[0])))

    # ── Resolve the explainer down the degradation ladder ──
    raw: list[FeatureContribution] | None = None
    used: Method = "permutation"
    if method in ("auto", "shap"):
        result = ShapExplainer.explain_one(
            score_fn, xs, X_background, feature_names=names, max_evals=max_evals
        )
        if result.available:
            raw, used = list(result.contributions), "shap"
    elif method == "lime":
        result = LimeExplainer.explain_one(
            score_fn, xs, X_background, feature_names=names, samples=max(max_evals, 100)
        )
        if result.available:
            raw, used = list(result.contributions), "lime"
    if raw is None:  # requested explainer unavailable, or method="permutation"
        raw = _ablation_contributions(score_fn, xs, X_background, names, score)
        used = "permutation"

    contributions = [
        Contribution(
            feature=c.feature,
            value=c.value,
            contribution=c.contribution,
            direction=_direction(c.contribution),
        )
        for c in raw
    ]

    # ── why: V2 factors first (they are the audited evidence), then the
    # model-side contributions phrased for supervisors ──
    why: list[str] = []
    if v2_explanation is not None:
        why.extend(f.detail for f in v2_explanation.factors[:_TOP_WHY])
    why.extend(_why_lines(contributions))

    confidence = model_confidence(
        score, score_fn=score_fn, x=xs, threshold=threshold, seed=seed
    )

    return AdvancedExplanation(
        device_id=x.device_id,
        anomaly_id=v2_explanation.anomaly_id if v2_explanation else None,
        rule_id=v2_explanation.rule_id if v2_explanation else None,
        v2_summary=v2_explanation.summary if v2_explanation else None,
        score=round(score, 6),
        why=why,
        how=_HOW_FR[used],
        contributions=contributions,
        model_confidence=confidence,
        method=used,
        generated_at=datetime.now(timezone.utc),
    )
