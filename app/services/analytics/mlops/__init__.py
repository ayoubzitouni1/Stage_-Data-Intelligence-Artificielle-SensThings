"""MLOps layer (V3 Part 6) — drift monitoring, versioning, auto-retraining.

Pure-library package: filesystem-only persistence (JSON/CSV under caller-
provided roots), zero imports of Mongo/Redis/app.config, all statistics in
stdlib Python. The worker and API routers wire it behind MLOPS_ENABLED.

Public surface:
  - MLOpsConfig               thresholds and policy knobs
  - psi / ks_statistic        drift statistics (from scratch)
  - FeatureDriftMonitor / PredictionDriftMonitor / ConceptDriftMonitor
  - DriftReport               uniform monitor verdict
  - DatasetVersioning         content-hashed dataset snapshots
  - ModelRegistry             versioned artifacts + champion/rollback
  - ExperimentTracker         JSON-file run tracking
  - RetrainingOrchestrator / RetrainDecision
  - build_mlops_status        global status dict for the API
"""

from app.services.analytics.mlops.config import MLOpsConfig
from app.services.analytics.mlops.drift import (
    ConceptDriftMonitor,
    DriftReport,
    FeatureDriftMonitor,
    PredictionDriftMonitor,
    ks_statistic,
    psi,
)
from app.services.analytics.mlops.registry import ModelRegistry
from app.services.analytics.mlops.report import build_mlops_status
from app.services.analytics.mlops.retraining import RetrainDecision, RetrainingOrchestrator
from app.services.analytics.mlops.tracking import ExperimentTracker
from app.services.analytics.mlops.versioning import DatasetVersioning

__all__ = [
    "MLOpsConfig",
    "psi",
    "ks_statistic",
    "DriftReport",
    "FeatureDriftMonitor",
    "PredictionDriftMonitor",
    "ConceptDriftMonitor",
    "DatasetVersioning",
    "ModelRegistry",
    "ExperimentTracker",
    "RetrainingOrchestrator",
    "RetrainDecision",
    "build_mlops_status",
]
