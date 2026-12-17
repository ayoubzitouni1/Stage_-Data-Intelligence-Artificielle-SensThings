"""Model confidence heuristic — how much should a supervisor trust a score?

HONESTY FIRST: this is a HEURISTIC in [0,1], not a calibrated probability.
It does not say "the model is right with probability p"; it says "this score
is far from the decision boundary and does not flip under tiny input noise",
which is what an operator actually wants to know before acting on an alert.

Two signals, both cheap:
  1. Margin — distance of the score from the decision threshold, normalized
     by the largest possible distance on the [0,1] scale. A score of 0.99
     against a 0.97 threshold is a coin-toss alert; 0.30 is a confident
     'normal'. The threshold defaults to 0.97 (MLDetectorRule's default);
     `calibration_hint` lets the caller pass the threshold actually deployed.
  2. Local stability (optional) — re-score the sample a few times under tiny
     feature jitter and measure the score spread. A model whose output moves
     wildly under ±2% input noise is extrapolating; its score deserves less
     trust. Requires `score_fn` + `x`; skipped (margin-only) otherwise.

Blend: 0.6 × margin + 0.4 × stability (margin alone when stability is not
computable). Weights are a documented design choice, not learned. Stdlib
only, deterministic via seed, one batched score_fn call for the jitter.
"""

import random
import statistics
from typing import Callable, Sequence

ScoreFn = Callable[[list[list[float]]], list[float]]

# A score spread of this magnitude (std, on the [0,1] scale) under tiny
# jitter maps stability to 0 — beyond it the score is pure noise.
_STD_FULL_INSTABILITY = 0.10


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def model_confidence(
    score: float,
    calibration_hint: float | None = None,
    *,
    score_fn: ScoreFn | None = None,
    x: Sequence[float] | None = None,
    threshold: float = 0.97,
    n_jitter: int = 5,
    jitter: float = 0.02,
    seed: int = 0,
) -> float:
    """Heuristic confidence in [0,1] for one anomaly score.

    Args:
        score: the model score in [0,1] (higher = more anomalous).
        calibration_hint: the decision threshold actually deployed, when
            known — overrides `threshold`. (Name kept generic: it is a hint
            about the score's calibration, not a probability.)
        score_fn / x: when both are given, local stability is measured by
            re-scoring `x` under n_jitter tiny perturbations (±jitter,
            relative to each feature's magnitude) in ONE batched call.
        threshold: default decision threshold (MLDetectorRule uses 0.97).
        n_jitter / jitter / seed: stability sampling knobs; deterministic.
    """
    thr = threshold if calibration_hint is None else float(calibration_hint)
    thr = _clamp01(thr)
    s = _clamp01(float(score))

    # 1 — Margin: 0 at the threshold, 1 at the farthest end of the scale.
    max_dist = max(thr, 1.0 - thr) or 1.0
    margin = _clamp01(abs(s - thr) / max_dist)

    # 2 — Local stability (optional).
    stability: float | None = None
    if score_fn is not None and x is not None and n_jitter > 0:
        rng = random.Random(seed)
        base = [float(v) for v in x]
        rows = [
            [v + jitter * max(1.0, abs(v)) * rng.uniform(-1.0, 1.0) for v in base]
            for _ in range(n_jitter)
        ]
        try:
            scores = [_clamp01(float(v)) for v in score_fn(rows)]
        except Exception:
            scores = []  # a failing model gets no stability credit, no crash
        if len(scores) >= 2:
            spread = statistics.pstdev(scores + [s])
            stability = _clamp01(1.0 - spread / _STD_FULL_INSTABILITY)

    if stability is None:
        return round(margin, 4)
    return round(_clamp01(0.6 * margin + 0.4 * stability), 4)
