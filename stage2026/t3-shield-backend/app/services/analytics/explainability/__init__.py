"""Advanced explainability (V3, Part 5) — XAI on top of the V2 Explainer.

Composition, not replacement: the V2 `Explainer` (rule evidence + profile
z-scores) stays the always-on narrative; this package ADDS model-side
attribution (global permutation importance, local SHAP/LIME or ablation
contributions), a confidence heuristic, and report exports (JSON +
self-contained HTML).

Degradation ladder (architecture rule 3): shap/lime/numpy are optional and
imported lazily inside functions. Missing libraries never raise — wrappers
answer `available=False` with a reason, and reports fall back to pure-stdlib
permutation/ablation attribution. This module imports cleanly on a bare
Python install.
"""

from app.services.analytics.explainability.confidence import model_confidence
from app.services.analytics.explainability.export import (
    from_json,
    save_html,
    save_json,
    to_html,
    to_json,
)
from app.services.analytics.explainability.importance import (
    FeatureImportanceResult,
    PermutationImportance,
    global_importance_from_model,
)
from app.services.analytics.explainability.report import (
    AdvancedExplanation,
    Contribution,
    build_report,
)
from app.services.analytics.explainability.shap_lime import (
    Availability,
    ExplainerUnavailable,
    FeatureContribution,
    LimeExplainer,
    LocalExplanation,
    ShapExplainer,
)

__all__ = [
    "AdvancedExplanation",
    "Availability",
    "Contribution",
    "ExplainerUnavailable",
    "FeatureContribution",
    "FeatureImportanceResult",
    "LimeExplainer",
    "LocalExplanation",
    "PermutationImportance",
    "ShapExplainer",
    "build_report",
    "from_json",
    "global_importance_from_model",
    "model_confidence",
    "save_html",
    "save_json",
    "to_html",
    "to_json",
]
