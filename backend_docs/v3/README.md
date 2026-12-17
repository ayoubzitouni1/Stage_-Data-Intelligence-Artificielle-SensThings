# V3 Intelligence Layer — Guide

Index of the V3 documentation. Start with
[../v3-architecture.md](../v3-architecture.md) (architecture, integration
seams, design rationale), then the per-module guides:

| Doc | Module | Content |
|---|---|---|
| [localization.md](localization.md) | `app/services/localization/` | fusion math, Kalman, dead reckoning, simulator, accuracy |
| [lstm.md](lstm.md) | `app/services/analytics/ml/lstm/` | temporal autoencoder pipeline, training CLI, rule |
| [correlation.md](correlation.md) | `app/services/analytics/correlation/` | sequence patterns, collaborative fraud, graph |
| [explainability.md](explainability.md) | `app/services/analytics/explainability/` | permutation/SHAP/LIME, confidence, exports |
| [mlops.md](mlops.md) | `app/services/analytics/mlops/` | PSI/KS drift, registry, auto-retraining |
| [heatmap.md](heatmap.md) | `app/services/analytics/heatmap/` | grids, bucketing, PNG/GeoJSON export |
| [digital-twin.md](digital-twin.md) | `app/services/analytics/digital_twin/` | twin state, journal, replay guide |
| [api.md](api.md) | `app/api/dashboard/*` | the 18 V3 routes, WS events, feature flags |

## Data flow (worker run)

```mermaid
flowchart TD
    HB[DeviceHeartbeat / futur firmware] --> TE[TelemetryEvent]
    TE -->|LOCALIZATION_ENABLED| SF[SimulatedFrameSource] --> LE[LocalizationEngine<br/>fusion + Kalman + DR]
    LE --> PF[(position_fixes)] & WSPOS[WS device.position] & TR[TrajectoryAnalyzer]
    TE --> PIPE[AnalyticsPipeline V2<br/>règles + ML + risque]
    PIPE --> AN[(anomalies)]
    AN -->|CORRELATION_ENABLED| CE[CorrelationEngine] --> CI[(correlated_incidents)] & WSCORR[WS device.incident.correlated]
    TE & LE & AN -->|DIGITAL_TWIN_ENABLED| TWIN[DigitalTwin] --> TS[(twin_snapshots)] & WSTWIN[WS device.digital_twin]
    LE & AN -->|HEATMAP_ENABLED| HM[HeatmapBuilder] --> WSHM[WS device.heatmap]
    TE -->|MLOPS_ENABLED| DRIFT[FeatureDriftMonitor] --> DF[drift/latest.json]
```

## Sequence — fraud detection end to end

```mermaid
sequenceDiagram
    participant D as Device
    participant W as Worker V3
    participant P as Pipeline V1/V2
    participant C as CorrelationEngine
    participant T as DigitalTwin
    participant F as Frontend (WS)
    D->>W: heartbeat (→ TelemetryEvent)
    W->>P: process_event
    P-->>W: FORBIDDEN_ZONE (anomalie)
    W->>C: feed([anomalies])
    C-->>W: CorrelatedIncident SEQ_FRAUDE_PROBABLE
    W->>T: apply_anomaly / apply_incident
    W-->>F: device.anomaly + device.incident.correlated + device.digital_twin
```

## Developer guide (the 7 rules)

1. **Pure cores** — nothing under `services/localization/` or the V3
   `services/analytics/*` subpackages imports Beanie/Redis/FastAPI/config.
   Persistence lives in `localization_bridge.py`, publication in
   `pubsub_v3.py`, orchestration in `workers/v3_intelligence.py`.
2. **V2 never imports V3.** Deleting the V3 packages leaves a working V2.
3. **Feature flags default OFF** — a V3 capability must be explicitly enabled
   (see api.md for the flag table).
4. **Scores are [0,1], higher = more anomalous**, empirical-CDF calibrated.
5. **FEATURE_NAMES is append-only** ; a persisted model refuses to load on a
   feature-layout mismatch.
6. **Heavy deps are lazy** (`numpy`, `sklearn`, `shap`, `lime`) — every module
   imports on a bare Python.
7. **Tests run without Mongo** — InMemory implementations everywhere; the
   full suite must stay green (`python -m pytest tests/ -q`).

## Load & capacity

`python -m app.simulator_v3.loadgen --devices 1000 --duration 30 --hz 0.2`
drives the real components in memory. Measured on the dev machine: 1000
devices → ~4000 events/s through rules+risk+twin+heatmap, 6000/6000 frames
localized. 10000 devices: use `--hz 0.1 --no-localization` for a pure
pipeline soak, then localization separately.

## Demo

`uvicorn app.demo.v3:app --port 8101` — self-contained V3 demo (no Mongo/
Redis): live room view, fraud scenario, replay controls, heatmap render.
The V1/V2 demo on port 8100 is untouched.
