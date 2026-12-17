# V3 Part 6 — MLOps (`app/services/analytics/mlops/`)

Drift monitoring, dataset/model versioning, experiment tracking and the
auto-retraining orchestrator. Pure-library package: **stdlib statistics only**
(no numpy/scipy/sklearn imports), **filesystem-only persistence** (JSON/CSV
under caller-provided root directories), zero imports of Mongo/Redis or
`app.config`. The V3 worker and the future `/api/v1/mlops` router wire it
behind the `MLOPS_ENABLED` flag.

```
mlops/
    config.py      MLOpsConfig — every threshold in one frozen dataclass
    drift.py       psi(), ks_statistic(), Feature/Prediction/Concept monitors
    versioning.py  DatasetVersioning — content-hashed snapshots
    registry.py    ModelRegistry — versioned artifacts + champion/rollback
    tracking.py    ExperimentTracker — JSON-file run store
    retraining.py  RetrainingOrchestrator + RetrainDecision
    report.py      build_mlops_status() — global status dict for the API
```

Tests: `tests/test_mlops.py` (no sklearn required).

---

## 1. Drift mathematics

All monitors compare a frozen **reference window** (typically the training
dataset) against a live **current window**, and only emit a verdict once
`min_reference_size` (100) and `min_current_size` (50) rows are available —
below that they report *"Données insuffisantes"* and never flag drift.

### PSI — Population Stability Index

```
PSI = Σ_i (p_ref_i − p_cur_i) · ln(p_ref_i / p_cur_i)
```

- Bins are **quantile-based on the reference** (default 10): each reference
  bin holds ~10% of the mass, so heavy-tailed features (`gap_s`,
  `stillness_s`) don't collapse into one outlier-dominated bin as with
  equal-width binning. Duplicate quantile edges (constant stretches) are
  deduplicated.
- Proportions are **epsilon-floored at 1e-4**: an empty bin contributes a
  large-but-finite penalty instead of `log(0)`.
- Interpretation (industry convention): `< 0.1` stable, `0.1–0.2` moderate
  shift, `> 0.2` major shift → default `psi_threshold = 0.2`.

### KS — two-sample Kolmogorov–Smirnov statistic

```
KS = max_x |F_ref(x) − F_cur(x)|      ∈ [0, 1]
```

Empirical CDFs evaluated at every pooled sample point. Rank-based and
scale-free; crucially it catches shifts on (near-)constant reference columns
(e.g. `healthy` always 1.0) where PSI's quantile bins collapse and PSI stays
at 0. Default `ks_threshold = 0.15`.

### The three monitors (all return the same `DriftReport`)

| Monitor | Watches | Drifted when |
|---|---|---|
| `FeatureDriftMonitor` | each `FEATURE_NAMES` column of `FeatureVector.as_list()` rows | any column has `psi > psi_threshold` **or** `ks > ks_threshold` |
| `PredictionDriftMonitor` | the model score distribution ([0,1] anomaly scores) | `psi > prediction_drift_threshold` or `ks > ks_threshold` |
| `ConceptDriftMonitor` | agreement rate between rule-based labels and ML flags | `reference_agreement − current_agreement > concept_drift_threshold` |

`DriftReport.as_dict()` shape:

```json
{
  "kind": "features",
  "drifted": true,
  "details": {"speed_mps": {"psi": 1.83, "ks": 0.91, "drifted": true}, "...": {}},
  "top_features": ["speed_mps"],
  "message": "Dérive détectée sur 1 caractéristique(s): speed_mps.",
  "reference_size": 300,
  "current_size": 150
}
```

`top_features` ranks drifting columns by how far past their thresholds they
went (`max(psi/psi_thr, ks/ks_thr)`), top 5. Usage pattern in the worker:
`set_reference()` once per champion, `observe()` per pipeline batch,
`report()` per V3 cycle, `clear_current()` after a retraining decision.

---

## 2. Dataset versioning (`DatasetVersioning`)

The version id **is** the first 12 hex chars of the SHA-256 of the canonical
CSV content (`FEATURE_NAMES` header + `repr()`-formatted floats). Same rows →
same id, `snapshot()` is idempotent and never duplicates storage.

```
<root>/
    3f2a91c04b7d/
        data.csv        # canonical content, exactly what was hashed
        manifest.json   # version, sha256 (full), row_count, columns,
                        # created_at, metadata, parent
```

API: `snapshot(rows, metadata=None, parent=None)`, `get(id)`,
`load_rows(id)` (for retraining from a snapshot), `list()` (oldest first),
`diff(a, b)` (row counts + hash identity). `parent` records lineage across
retraining cycles.

## 3. Model registry layout (`ModelRegistry`)

Artifacts are **opaque** (a `.joblib` file or a whole model directory) —
the registry never loads models, so it serves the sklearn detectors and the
NumPy LSTM identically without importing either.

```
<root>/
    isolation_forest/
        champion.json          # {"champion": "v0002", "history": ["v0001"]}
        v0001/
            metadata.json      # name, version, artifact, metrics, params,
                               # dataset_version, tags, created_at
            isolation_forest.joblib
        v0002/
            metadata.json
            isolation_forest.joblib
```

- Versions are sequential per name (`v0001`, `v0002`, …) — supervisors
  compare "v0003 vs v0004", not hashes.
- `champion.json` keeps the promotion **history as a stack**: `rollback()`
  is a pop, restoring the exact previous champion. Pointer moves only —
  **artifacts are never deleted**.
- `compare(name, va, vb)` returns per-metric `{a, b, delta}` on the stored
  metrics dicts (same shape as `evaluation.evaluate_model()`: `precision`,
  `recall`, `f1`, `fpr`, …).

## 4. Experiment tracking (`ExperimentTracker`)

One JSON file per run under `<root>/runs/<run_id>.json`, written via
temp-file + `os.replace` (append-safe: concurrent runs never share a file, a
crashed write can't corrupt an existing record). Attached artifacts (files
copied, or text blobs) live under `<root>/artifacts/<run_id>/`.

Lifecycle: `start_run(name, params) → run_id`, `log_metrics(run_id, dict)`,
`log_artifact(run_id, path_or_text, label)`, `end_run(run_id, status,
extra=None)`. Queries: `list_runs(name=None)` newest first,
`history(name)` chronological metric series, `get_run(run_id)`.

---

## 5. Auto-retraining decision flow (`RetrainingOrchestrator`)

```
maybe_retrain(drift_report, rows, model_name)
        │
        ▼
  drift_report.drifted ? ──no──► "skipped: no drift"
        │ yes
        ▼
  cooldown elapsed ?     ──no──► "skipped: cooldown"
        │ yes  (attempt timestamp recorded — failed attempts cool down too)
        ▼
  snapshot dataset (DatasetVersioning, lineage)      ──error──► "failed"
        ▼
  trainer(dataset_version | rows) → (artifact, params) ──error──► "failed"
        ▼
  evaluator(artifact) → metrics dict                  ──error──► "failed"
        ▼
  register challenger in ModelRegistry (audit trail, always)
        ▼
  challenger[monitored_metric] ≥ champion + min_gain_to_promote
  (or no champion) ?
        │ yes                          │ no
        ▼                              ▼
   promote() → "promoted"       "rejected: worse" (champion kept)
```

Guarantees:

- **"Deploy only if better" is structural**: promotion happens in exactly one
  code path behind the min-gain gate.
- **Every call logs a full tracker run** (params include the drift kind and
  top features; `extra` carries the entire `RetrainDecision`), including
  skips — the history answers "why did nothing happen?" too.
- **Never raises**: trainer/evaluator/snapshot failures are caught, the
  traceback is attached to the run as the `erreur` artifact, and the decision
  is `"failed"`.
- The **clock is injected** (`clock: Callable[[], float] = time.time`) so
  cooldown behaviour is deterministic under test.

`RetrainDecision` fields: `decision`, `reason` (French), `model_name`,
`challenger_version`, `challenger_metrics`, `champion_metric`,
`dataset_version`, `run_id` + `as_dict()`.

## 6. Wiring the real trainer / evaluator

The orchestrator receives **injected callables** — it never imports sklearn.
The real pipeline is a thin wrapper around the existing conventions of
`analytics/ml/train.py` and `analytics/evaluation.py`:

```python
from app.services.analytics.ml.registry import create_model
from app.services.analytics.evaluation import evaluate_model
from app.services.analytics.mlops import (
    DatasetVersioning, ExperimentTracker, MLOpsConfig, ModelRegistry,
    RetrainingOrchestrator,
)

versioning = DatasetVersioning("mlops_data/datasets")

def trainer(dataset_version_or_rows):
    # The orchestrator passes the snapshot id when versioning is wired.
    rows = (versioning.load_rows(dataset_version_or_rows)
            if isinstance(dataset_version_or_rows, str) else dataset_version_or_rows)
    model = create_model("isolation_forest")          # ml/registry.py
    model.fit(rows)                                   # one-class, normal rows only
    path = "mlops_data/tmp/isolation_forest.joblib"
    model.save(path)                                  # ml/base.py joblib convention
    return path, {"model": "isolation_forest"}

def evaluator(artifact_path):
    model = create_model("isolation_forest").load(artifact_path)
    return evaluate_model(model, X_holdout, y_holdout)   # {"f1": ..., "precision": ...}

orch = RetrainingOrchestrator(
    config=MLOpsConfig(),
    registry=ModelRegistry("mlops_data/registry"),
    tracker=ExperimentTracker("mlops_data/runs"),
    trainer=trainer,
    evaluator=evaluator,
    versioning=versioning,
)
decision = orch.maybe_retrain(feature_monitor.report(), rows, "isolation_forest")
```

Notes:

- Follow `train.py`'s regime: fit on **normal rows only** (rule labels as a
  weak filter), evaluate on the held-out labeled rows — the returned dict
  already has the `f1` key the default `monitored_metric` expects.
- The evaluation set must stay **frozen** across champion and challengers,
  otherwise the min-gain comparison is meaningless.
- Deploying the promoted champion = copying
  `registry.artifact_path(name, version)` into the directory that
  `ml/registry.load_models()` scans.

## 7. Configuration reference (`MLOpsConfig`)

| Field | Default | Meaning |
|---|---|---|
| `psi_threshold` | `0.2` | per-feature PSI above which a column is drifted |
| `ks_threshold` | `0.15` | per-feature / score KS above which drift is flagged |
| `prediction_drift_threshold` | `0.2` | PSI threshold on the model score distribution |
| `concept_drift_threshold` | `0.1` | max tolerated drop of rule/ML agreement vs reference |
| `min_reference_size` | `100` | rows required in the reference window before any verdict |
| `min_current_size` | `50` | rows required in the current window before any verdict |
| `min_gain_to_promote` | `0.02` | challenger must beat champion by this margin on the monitored metric |
| `monitored_metric` | `"f1"` | key of the evaluator's metrics dict used for the champion gate |
| `retrain_cooldown_s` | `3600.0` | minimum seconds between retraining attempts per model |

The dataclass is frozen; build a tuned instance per environment (the future
worker reads its values from feature flags / env and constructs it — this
package never reads `app.config`).
