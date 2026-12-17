# V3 Explainability — advanced XAI (`app/services/analytics/explainability/`)

**Status:** Part 5 of the V3 intelligence layer (see `backend_docs/v3-architecture.md`).
**Position in the stack:** sits ON TOP of the V2 Explainer
(`app/services/analytics/explain.py`) — it composes with it and never
replaces it. Pure core: no Beanie, Redis, FastAPI or `app.config` imports.

## What it adds over V2

The V2 `Explanation` answers "why did this RULE fire?" (rule evidence +
profile z-scores). It cannot answer "why did the MODEL score this event
0.98?". This package adds exactly that:

| Question | Module | Output |
|---|---|---|
| Which features drive the model globally? | `importance.py` | `list[FeatureImportanceResult]` |
| Which features drove THIS score? | `shap_lime.py` / `report.py` | signed per-feature contributions |
| How much should the score be trusted? | `confidence.py` | heuristic confidence in [0,1] |
| How do I show all of this to a supervisor? | `report.py` + `export.py` | `AdvancedExplanation` → JSON / HTML |

## Methods

### Permutation importance (global) — `importance.py`

For each feature *j*: shuffle column *j* of a background matrix (breaking
the feature↔score relationship while preserving the column's marginal
distribution), re-score, and measure

```
importance_j = mean over n_repeats of  mean_i |score(X_perm)_i − score(X)_i|
std_j        = std of that quantity over the n_repeats shuffles
```

Model-agnostic (only needs `score_fn(list[list[float]]) -> list[float]`,
i.e. `MLModel.score`), pure stdlib (`random.Random(seed)` — deterministic:
same seed + same background = identical output), no refitting. A feature the
model ignores gets importance exactly 0.

`global_importance_from_model(model, X_background=None)` first tries the
estimator's own `feature_importances_` through guarded `getattr` chains on
`model._pipeline.named_steps["model"]` (tree ensembles expose it; the four
V2 models do not), and otherwise falls back to permutation importance on
`model.score` — `X_background` is then required.

### SHAP / LIME (local) — `shap_lime.py`

Thin wrappers over the optional libraries, both speaking the platform
contract (rows in `FEATURE_NAMES` order, scores in [0,1]):

- `ShapExplainer.explain_one(...)` — KernelSHAP (`shap.KernelExplainer`)
  over the raw `score_fn`; Shapley-grade attribution of the gap between this
  event's score and the background average.
- `LimeExplainer.explain_one(...)` — LIME tabular in regression mode on the
  anomaly score; weights of a local linear surrogate.

Both expose `availability()` and NEVER raise: a missing library or a runtime
failure inside it returns an `ExplainerUnavailable` dataclass
(`available=False`, French `reason`, empty contributions).

### Ablation attribution (local fallback, always available) — `report.py`

The permutation-method local attribution used when SHAP/LIME are absent:

```
contribution_j = score(x) − score(x with x_j ← background mean of column j)
```

Signed (positive = the observed value pushes the score UP vs. the "average"
event), one single batched `score_fn` call for all 20 features, pure stdlib.
It is the local counterpart of the global permutation importance — an
occlusion estimate, not a Shapley value, and the report labels it honestly
(`method="permutation"`).

### Confidence heuristic — `confidence.py`

`model_confidence(score, calibration_hint=None, *, score_fn=None, x=None, …)`
combines two cheap signals:

1. **Margin** — `|score − threshold| / max(threshold, 1 − threshold)`;
   0 at the decision threshold (coin-toss alert), 1 at the far end of the
   scale. Threshold defaults to 0.97 (`MLDetectorRule` default);
   `calibration_hint` passes the threshold actually deployed.
2. **Local stability** (optional, needs `score_fn` + `x`) — re-score the
   sample under `n_jitter` tiny perturbations (±2 % relative, one batched
   call, seeded) and map the score spread to [0,1]
   (`std ≥ 0.10 → stability 0`).

Blend: `0.6·margin + 0.4·stability` (margin alone when stability is not
computable). **This is a documented heuristic, not a calibrated
probability** — it says "far from the boundary and stable under noise",
nothing more. The HTML export repeats this caveat verbatim.

## Degradation ladder

Architecture rule 3 made concrete — every rung is a silent, labeled fallback:

```
method="auto"
  ├─ shap importable and working ──────────► method="shap"   (KernelSHAP)
  └─ shap missing OR failing at runtime ───► method="permutation" (ablation)
method="lime": same shape (lime → permutation)
method="permutation": pure stdlib, always works
```

- No ImportError anywhere, at import time or call time; wrappers report
  `available=False` + reason instead.
- `AdvancedExplanation.method` always names what actually ran, so consumers
  know whether the attribution is Shapley-grade or an ablation estimate.
- The whole package (importance + reports + both exports) works with the
  base venv (numpy/sklearn only, both also lazily imported); shap/lime are
  never required.

## Report — `report.py`

`build_report(score_fn, x: FeatureVector, X_background, method="auto",
v2_explanation=None, …) -> AdvancedExplanation` (pydantic):

- `device_id`, `anomaly_id`/`rule_id`/`v2_summary` (from the V2
  `Explanation` when given), `score`, `generated_at` (UTC).
- `why` — French lines for supervisors: the V2 factors first (they are the
  audited evidence), then the top model contributions phrased with the
  shared `FEATURE_LABELS`.
- `how` — French description of the method that actually produced the
  contributions.
- `contributions` — all 20 features: `{feature, value, contribution,
  direction}` with `direction ∈ {hausse, baisse, neutre}`.
- `model_confidence`, `method ∈ {shap, lime, permutation}`.

## Exports — `export.py`

- **JSON** — `to_json` / `from_json` / `save_json`: lossless pydantic
  round-trip (`AdvancedExplanation.model_validate_json`).
- **HTML** — `to_html` / `save_html`: fully self-contained (inline CSS,
  inline SVG, zero external assets/URLs — opens from a USB stick in an
  air-gapped control room). Contains the score/confidence/method header, the
  `why`/`how` sections, a diverging horizontal SVG bar chart of the
  contributions (positive = red = pushes the risk up, negative = blue;
  the blue↔red pair and both surfaces were validated for color-blind
  separation and contrast in light AND dark mode), native `<title>` hover
  tooltips, direct value labels on the top 3 bars only, and a full table
  view of every contribution (the accessibility fallback — identity is
  never color-alone). Dark mode via `prefers-color-scheme` plus a
  `data-theme` override hook.

## Performance guidance

Everything here runs on the worker CPU next to the scoring path:

| Knob | Default | Cost shape |
|---|---|---|
| `PermutationImportance(n_repeats=5)` | 5 | `n_features × n_repeats` batched `score_fn` calls of `len(X_background)` rows — keep the background ≤ a few hundred rows |
| `ShapExplainer.explain_one(max_evals=100)` | 100 | KernelSHAP cost ≈ `max_evals × background` model evaluations; background is capped at 25 rows inside the wrapper |
| `LimeExplainer.explain_one(samples=200)` | 200 | one surrogate fit over `samples` perturbed rows |
| Ablation contributions | — | ONE batched call of `n_features` rows — cheap enough for every anomaly |
| `model_confidence(n_jitter=5)` | 5 | one batched call of `n_jitter` rows |

Recommended worker posture: ablation + confidence on every anomaly;
SHAP only behind the `SHAP_ENABLED` flag (wired by the caller — this pure
core never reads `app.config`) and only for anomalies a supervisor opens.

## Composition with the V2 Explainer

```python
v2 = Explainer().explain(anomaly, fv, profile)          # V2 — unchanged
report = build_report(model.score, fv, X_background,     # V3 — additive
                      method="auto", v2_explanation=v2)
save_html(report, f"explanations/{anomaly.id}.html")
```

V2 keeps answering on its own everywhere it does today; the V3 report is an
optional enrichment produced alongside it. Deleting this package leaves the
V2 platform untouched (imports flow V3 → V2 only).

## Tests

`tests/test_explainability.py` — 14 tests, stdlib-path only, green with or
without shap/lime installed (the shap-missing path is forced with a
`sys.modules["shap"] = None` monkeypatch, so it is exercised even on a
machine that has shap).
