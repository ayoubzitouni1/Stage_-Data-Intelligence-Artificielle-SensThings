# V3 Intelligence Layer — Architecture

**Status:** in development on branch `ai/v3-intelligence`.
**Prime directive:** V3 is 100% additive. No existing endpoint, model, Redis
message, worker behaviour or test changes. Every V3 capability sits behind a
feature flag defaulting to a safe value, and the platform with all V3 flags
off is byte-for-byte the V2 platform.

---

## 1. Where V3 plugs into the existing platform (analysis result)

The V1/V2 stack already exposes exactly the seams V3 needs — none of them
require modification:

| Seam | Contract | How V3 uses it |
|---|---|---|
| `TelemetryEvent` (`app/services/anomaly/events.py`) | Already carries the *future* fields `position: Position \| None`, `rssi_dbm`, `seat` — None today | Localization consumes simulated/firmware sensor frames and *produces* `Position`; when firmware data arrives only the bridge changes |
| `Position` (same file) | `{x, y}` meters, room-plan origin | The single position type used by localization, heatmaps, digital twin |
| `AnomalyRule` / `BaseMLDetector` (`rules/base.py`, `detectors.py`) | "A detector IS a rule": subclass, implement `score()`, `engine.register_rule()` | The LSTM detector (`ML_LSTM_TEMPORAL_ANOMALY`) is one more rule — cooldowns, persistence, API, demo apply unchanged |
| `FeatureVector` / `FEATURE_NAMES` (`analytics/features.py`) | Append-only ordered feature contract | LSTM windows are sequences of `FeatureVector.as_list()`; drift monitors watch the same columns; SHAP/LIME explain the same columns |
| `AnalyticsPipeline` (`analytics/pipeline.py`) | Pure compute; callers persist/publish | V3 wraps it (composition): `V3Pipeline` *contains* an `AnalyticsPipeline` untouched, and post-processes its `PipelineResult` |
| `AnomalyEvent` | Storage-agnostic anomaly record | Correlation consumes streams of `AnomalyEvent` (from any repository) — it never queries Mongo itself |
| Worker pattern (`workers/anomaly_engine.py`) | Module singleton + durable cursor + flag-gated `run_*()` | V3 adds `workers/v3_intelligence.py`, a *new* job registered in `main_worker.py` behind its own flags |
| Pub/sub (`services/pubsub.py`) | Anomalies ride `devices:{client_id}` with a `type` discriminator; WS fan-out is type-agnostic | V3 events (`device.position`, `device.trajectory`, `device.risk.live`, `device.heatmap`, `device.digital_twin`) ride the same channel from a *new* module `services/pubsub_v3.py` — zero change to `pubsub.py` or the WS handler |
| API pattern (`api/dashboard/analytics.py`) | client_id from JWT, org-subtree clamp, `ResponseEnvelope`, `@require_permission` | Each V3 router is a new file registered additively in `main_dashboard.py` |
| ML packaging (`analytics/ml/base.py`) | higher = more anomalous, empirical-CDF normalization to [0,1], joblib persistence, feature-names guard | The LSTM model follows the identical conventions so RiskScorer fusion and MLOps comparison work uniformly |

**Why composition, not extension of V2 classes:** the no-regression guarantee
is structural, not disciplinary. V3 code *imports* V2 contracts; V2 never
imports V3. Deleting `app/services/localization/` and the V3 packages leaves
a working V2 platform. That is also why flags default OFF for V3 (unlike
`ANOMALY_ENGINE_ENABLED`/`ANALYTICS_ENABLED` which stay ON: they are shipped
V1/V2 behaviour).

## 2. Package map

```
app/services/localization/          # Part 1+2 — sensor fusion & trajectory
    interfaces.py     # PositionSource, SensorFusionEngine, LocalizationEngine (Protocols)
    models.py         # SensorFrame (RSSI/BLE/UWB/IMU readings), PositionEstimate, AnchorDef
    filters.py        # KalmanFilter2D (CV model) + StateEstimator protocol for EKF/UKF/PF later
    fusion.py         # WeightedFusionEngine: multilateration (RSSI/BLE/UWB) + IMU dead-reckoning blend
    positioning.py    # DefaultLocalizationEngine: frames → fused fix → Kalman → PositionEstimate
    trajectory.py     # Trajectory, TrajectoryPoint, TrajectoryAnalyzer (distance, stillness, turns…)
    simulator.py      # RoomSimulator: ground-truth walks → realistic noisy SensorFrames
    evaluation.py     # RMSE / CEP / per-source precision vs simulator ground truth

app/services/analytics/ml/lstm/     # Part 3 — temporal autoencoder
    config.py         # LSTMConfig (window, hidden, epochs, lr, threshold…)
    windows.py        # WindowGenerator: FeatureVector stream → overlapping windows + MinMax normalizer
    model.py          # LSTMAutoencoder — pure NumPy (fwd+BPTT, Adam); no torch/tf dependency
    dataset.py        # DatasetBuilder: normal-only sequence dataset from telemetry/CSV
    trainer.py        # Trainer: fit on normal windows, calibrate reconstruction-error CDF
    predictor.py      # Predictor: window → reconstruction error → [0,1] score
    persistence.py    # save/load via joblib (same feature-names guard as ml/base.py)
    rule.py           # LSTMTemporalDetector(BaseMLDetector) — rule_id ML_LSTM_TEMPORAL_ANOMALY
    train_cli.py      # python -m app.services.analytics.ml.lstm.train_cli
    evaluation.py     # P/R/F1 over scenario grid (reuses analytics/evaluation.py conventions)

app/services/analytics/correlation/ # Part 4 — event correlation
    models.py         # CorrelatedIncident, SequencePattern, CorrelationConfig
    window.py         # SlidingEventWindow over AnomalyEvent streams (per device / per room)
    sequences.py      # Temporal rule engine: ordered pattern matching (e.g. OFFLINE→ZONE_EXIT→RF)
    collaborative.py  # Cross-device synchronisation detector (pairwise time-alignment score)
    graph.py          # CorrelationGraph: nodes=devices/anomalies, weighted edges, JSON export
    engine.py         # CorrelationEngine facade: feed(anomalies) → incidents + graph

app/services/analytics/explainability/  # Part 5 — advanced XAI
    importance.py     # PermutationImportance + model-based FeatureImportance (pure Python)
    shap_lime.py      # SHAP / LIME wrappers — lazy imports, graceful degradation if not installed
    report.py         # ExplanationReport: why/how/per-feature contribution/model confidence
    export.py         # JSON + self-contained HTML (inline SVG bar charts, no external assets)

app/services/analytics/mlops/       # Part 6 — MLOps
    drift.py          # PSI + KS statistics: data/feature/prediction/concept drift monitors
    registry.py       # ModelRegistry: versioned model dirs + metadata + promote/rollback
    versioning.py     # DatasetVersioning: content-hashed dataset snapshots
    tracking.py       # ExperimentTracker: runs, params, metrics (JSON-file backend)
    retraining.py     # RetrainingOrchestrator: drift > threshold → retrain → evaluate → promote iff better
    config.py         # MLOpsConfig (thresholds, windows, min gain to promote…)

app/services/analytics/heatmap/     # Part 7 — heatmaps
    grid.py           # HeatmapGrid: 2D binning of positions/anomalies/RF hits
    builder.py        # HeatmapBuilder: by room / center / day / hour / frequency band
    export.py         # JSON, GeoJSON (FeatureCollection of cells), PNG (pure-stdlib zlib writer)

app/services/analytics/digital_twin/ # Part 8 — digital twin & replay
    models.py         # Room, TwinDevice, Candidate, Zone(view), Path, Incident, TwinSnapshot
    twin.py           # DigitalTwin: live in-memory room state fed by events/positions/anomalies
    replay.py         # ReplayEngine: recorded session → play/pause/seek/speed, frame iterator
    snapshots.py      # SnapshotStore protocol + InMemory impl (Mongo impl in bridge)

app/services/localization_bridge.py # Mongo/Redis adapters for V3 (same role as anomaly_bridge)
app/services/pubsub_v3.py           # publish_position/trajectory/risk_live/heatmap/twin (devices:{client_id})
app/workers/v3_intelligence.py      # flag-gated worker job orchestrating V3 per run
app/api/dashboard/{localization,trajectory,heatmaps,digital_twin,mlops,correlation,lstm}.py
app/models/{position_fix,correlated_incident,twin_snapshot,model_version}.py  # new Beanie docs
app/simulator_v3/loadgen.py         # 100/1k/10k device load generator (offline tool)
```

## 3. Design rules every V3 module follows (inherited from V1/V2)

1. **Pure core.** No module under `services/localization/` or the new
   `services/analytics/*` subpackages imports Beanie, Redis, FastAPI or
   `app.config`. Persistence/publication live in bridges, workers and routers.
2. **Protocols at the edges.** Storage and telemetry access go through
   `typing.Protocol` interfaces with an InMemory implementation (tests, demo)
   and a Mongo implementation (bridge).
3. **Lazy heavy deps.** `numpy`/`sklearn`/`shap`/`lime` are imported inside
   functions; every package must *import* cleanly on a bare Python install.
   SHAP/LIME missing → explainability degrades to permutation importance with
   a clear `available=False` marker, never an ImportError at import time.
4. **Score convention.** Anomaly-ish scores are always [0,1], higher = more
   anomalous, normalized by empirical CDF against a calibration set.
5. **Append-only contracts.** `FEATURE_NAMES` untouched; new event types are
   new `type` strings on the existing Redis channel; new API routes only.
6. **Tests without Mongo.** Unit + scenario tests exercise the pure cores via
   InMemory implementations. Integration tests cover bridge/worker wiring with
   fakes, not a live database.
7. **French user-facing strings, English code/docs** (matches V1/V2).

## 4. Feature flags (all new, all additive)

| Flag | Default | Gates |
|---|---|---|
| `LOCALIZATION_ENABLED` | `False` | fusion engine in the worker + `/api/v1/localization` data production |
| `KALMAN_ENABLED` | `True` | Kalman smoothing inside the localization engine (off = raw fused fixes) |
| `LSTM_ENABLED` | `False` | registration of `ML_LSTM_TEMPORAL_ANOMALY` in the engine |
| `CORRELATION_ENABLED` | `False` | correlation engine in the worker |
| `DIGITAL_TWIN_ENABLED` | `False` | twin state maintenance + snapshots |
| `HEATMAP_ENABLED` | `False` | heatmap accumulation + publication |
| `MLOPS_ENABLED` | `False` | drift monitoring + auto-retraining orchestrator |
| `SHAP_ENABLED` | `False` | SHAP/LIME computation (they are CPU-heavy) |
| `LSTM_MODEL_DIR`, `V3_INTERVAL_SECONDS`, drift thresholds… | sane defaults | tuning knobs |

`KALMAN_ENABLED` defaults ON because it only matters once
`LOCALIZATION_ENABLED=true`; the master switch stays OFF.

## 5. Data flow (V3 worker run)

```
DeviceHeartbeat / (future) sensor frames
        │ MongoTelemetrySource (V2, unchanged)          SimulatedSensorSource (until firmware)
        ▼                                                       │
   TelemetryEvent ──────────────► LocalizationEngine ◄──────────┘   [LOCALIZATION_ENABLED]
        │                             │ PositionEstimate (x,y,confidence,error,speed,heading,accel)
        │                             ├─► event.position enrichment (in V3 worker only)
        │                             └─► publish device.position / PositionFix upsert
        ▼
   AnalyticsPipeline (V2, unchanged; LSTM rule registered iff LSTM_ENABLED)
        │ PipelineResult (anomalies, features, risk, explanations)
        ├─► CorrelationEngine → CorrelatedIncident + graph   [CORRELATION_ENABLED]
        ├─► HeatmapBuilder accumulation                      [HEATMAP_ENABLED]
        ├─► DigitalTwin.apply(...) + snapshots               [DIGITAL_TWIN_ENABLED]
        ├─► DriftMonitor.observe(features, scores)           [MLOPS_ENABLED]
        └─► publish device.risk.live on risk-level change
```

The V3 worker never mutates V2 collections; it writes to its own new
collections (`position_fixes`, `correlated_incidents`, `twin_snapshots`,
`model_versions`) and publishes new event types.

## 6. Algorithmic choices (and why)

- **Kalman (constant-velocity model) first.** In-room movement at walking
  speed with ~1 Hz fixes is exactly the CV-model sweet spot; EKF/UKF/PF add
  value only with nonlinear observation models (raw RSSI ranging) — the
  `StateEstimator` protocol keeps those as drop-in replacements.
- **Fusion = per-source weighted least-squares multilateration + IMU blend.**
  Honest about today's reality: sources carry per-reading quality; UWB (σ≈0.3 m)
  dominates BLE (σ≈2 m) and RSSI (σ≈4 m) through inverse-variance weights, and
  IMU dead-reckoning bridges gaps between radio fixes. No deep learning where
  geometry suffices.
- **LSTM autoencoder in pure NumPy.** torch/tf are heavy, GPL-free deployment
  on the worker image matters, and the sequence lengths (≤64 steps × 20
  features) train in seconds on CPU. Same CDF calibration as every other model
  so the RiskScorer fuses it like the rest. ONNX export is a `persistence.py`
  concern, joblib is the default (consistent with V2).
- **Correlation via explicit temporal patterns + pairwise sync scores,** not a
  learned sequence model: incident semantics ("offline then zone-exit then RF
  hit") must be auditable by supervisors — this is an evidence product.
- **Drift via PSI/KS on the FeatureVector columns** the models actually
  consume; prediction drift on score distributions; concept drift proxied by
  rule/ML agreement shift. Auto-retrain gate: challenger must beat champion on
  the frozen evaluation grid by `min_gain` — "deploy only if better" is a hard
  rule, not advice.
- **Heatmap PNG via a stdlib zlib PNG writer** — no matplotlib on the worker
  image; JSON/GeoJSON are the machine formats, PNG is a convenience render.

## 7. Delivery plan (small, always-green commits)

1. `backend_docs/v3-architecture.md` (this file)
2. `services/localization/` core + unit tests
3. Trajectory analyzer + simulator + evaluation + scenario tests
4. `analytics/ml/lstm/` + rule + CLI + tests
5. `analytics/correlation/` + tests
6. `analytics/explainability/` + tests
7. `analytics/mlops/` + tests
8. `analytics/heatmap/` + tests
9. `analytics/digital_twin/` + tests
10. Config flags + `pubsub_v3` + bridges + Mongo models + worker + API routers + integration tests
11. Load simulator + scenario suite
12. Docs (guides) + demo V3 tab + final full-suite run

Each step lands only if `python -m pytest tests/ -q` is green.
