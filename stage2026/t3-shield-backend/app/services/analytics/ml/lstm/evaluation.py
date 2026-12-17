"""Evaluation of a fitted Predictor on labeled windows — pure Python.

Same conventions as analytics/evaluation.py: confusion counts + precision /
recall / F1 / FPR (rounded to 3 decimals) at the configured threshold, plus
a threshold-free separation statistic:

  auc = P(score(anomalous) > score(normal))   (rank-based, ties count ½)

The AUC answers "does the model order anomalies above normals at all?"
independently of the operating threshold — 0.5 is coin-flip, 1.0 is perfect
separation. It is computed by rank comparison (Mann-Whitney), no sklearn.
"""

import bisect
from collections.abc import Sequence

from app.services.analytics.ml.lstm.predictor import Predictor
from app.services.analytics.ml.lstm.windows import Window


def _prf(tp: int, fp: int, fn: int, tn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "fpr": round(fpr, 3),
    }


def evaluate(
    predictor: Predictor,
    normal_windows: Sequence[Window],
    anomalous_windows: Sequence[Window],
    threshold: float | None = None,
) -> dict[str, float | int]:
    """Score both window sets and report confusion metrics + AUC.

    normal_windows are label 0, anomalous_windows label 1; a window is
    predicted anomalous when its CDF score >= threshold (defaults to the
    predictor's configured threshold).
    """
    if not normal_windows or not anomalous_windows:
        raise ValueError("evaluate: il faut au moins une fenêtre normale ET une anormale")
    thr = threshold if threshold is not None else predictor.config.threshold

    normal_scores = [predictor.score_window(w) for w in normal_windows]
    anomalous_scores = [predictor.score_window(w) for w in anomalous_windows]

    tp = sum(1 for s in anomalous_scores if s >= thr)
    fn = len(anomalous_scores) - tp
    fp = sum(1 for s in normal_scores if s >= thr)
    tn = len(normal_scores) - fp

    # Rank-based AUC: for each anomalous score, count normal scores below it
    # (ties contribute one half) against a sorted normal-score list.
    sorted_normal = sorted(normal_scores)
    rank_sum = 0.0
    for s in anomalous_scores:
        below = bisect.bisect_left(sorted_normal, s)
        ties = bisect.bisect_right(sorted_normal, s) - below
        rank_sum += below + 0.5 * ties
    auc = rank_sum / (len(normal_scores) * len(anomalous_scores))

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "threshold": thr,
        "auc": round(auc, 3),
        "normal_mean_score": round(sum(normal_scores) / len(normal_scores), 3),
        "anomalous_mean_score": round(sum(anomalous_scores) / len(anomalous_scores), 3),
        "n_normal": len(normal_scores),
        "n_anomalous": len(anomalous_scores),
        **_prf(tp, fp, fn, tn),
    }


__all__ = ["evaluate"]
