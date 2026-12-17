"""T3-Shield behavioural analytics platform (V2).

Layers on top of the rule-based anomaly engine (app/services/anomaly):

  features.py    — FeatureVector: THE single feature contract (rules, ML,
                   risk, explanations and dataset export all consume it)
  trajectory.py  — per-device trajectory reconstruction + movement stats
  timeline.py    — unified per-device event timeline
  profile.py     — online behavioural profile (Welford) per device
  risk.py        — composite, explainable 0-100 risk score
  explain.py     — explanations for anomalies (rule + feature deviations)
  dataset.py     — training-dataset accumulation and CSV/Parquet export
  ml/            — pluggable ML models (IForest, LOF, OC-SVM, AutoEncoder)
  evaluation.py  — precision / recall / F1 / FPR over labeled scenarios
  pipeline.py    — AnalyticsPipeline orchestrating everything per event

Dependency policy: everything except ml/ and Parquet export is pure Python —
the analytics core runs (and is tested) without numpy/sklearn/pandas.
"""

from app.services.analytics.features import FEATURE_NAMES, FeatureExtractor, FeatureVector
from app.services.analytics.pipeline import AnalyticsPipeline, PipelineResult

__all__ = [
    "AnalyticsPipeline",
    "FeatureExtractor",
    "FeatureVector",
    "FEATURE_NAMES",
    "PipelineResult",
]
