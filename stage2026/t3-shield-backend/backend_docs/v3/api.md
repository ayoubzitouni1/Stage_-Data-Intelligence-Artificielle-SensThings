# V3 API & WebSocket reference

Everything here is ADDITIVE: no V1/V2 route, payload or WS message changed.
Auth on every route: JWT client isolation + org_unit subtree clamp + standard
`ResponseEnvelope` + `can_view_devices`.

## Feature flags

| Flag | Default | Effect |
|---|---|---|
| `LOCALIZATION_ENABLED` | false | worker produces position fixes (simulated frames today) |
| `KALMAN_ENABLED` | true | smoothing inside the localization engine |
| `LSTM_ENABLED` + `LSTM_MODEL_DIR` | false / "" | registers `ML_LSTM_TEMPORAL_ANOMALY` in the V1 engine |
| `CORRELATION_ENABLED` | false | worker correlates anomalies into incidents |
| `DIGITAL_TWIN_ENABLED` | false | twin state + snapshots |
| `HEATMAP_ENABLED` | false | heatmap accumulation + WS hints |
| `MLOPS_ENABLED` | false | drift monitoring → `MLOPS_ROOT/drift/latest.json` |
| `SHAP_ENABLED` | false | SHAP/LIME (else permutation importance) |
| `V3_INTERVAL_SECONDS` / `V3_BATCH_SIZE` | 30 / 500 | worker cadence/bound |
| `TWIN_SNAPSHOT_INTERVAL_SECONDS` | 120 | snapshot cadence |
| `MLOPS_ROOT` | /data/mlops | registry/experiments/datasets/drift root |

## Routes

### /api/v1/localization
- `GET /status` — flags + room geometry + source (`simulated`/`firmware`)
- `GET /positions?org_unit_id&limit` — latest fix per device (scoped)
- `GET /positions/{device_id}?limit` — chronological fix history

### /api/v1/trajectory
- `GET /{device_id}?limit&points` — `stats` (distance, still/moving time,
  speeds, turns, bbox — see localization.md) + downsampled `path`

### /api/v1/heatmaps
- `GET ?kind=movement|anomaly|rf&org_unit_id&day&hour&band&hours_back&format=json|geojson|png`
  Built on demand from `position_fixes` / `anomalies` (placed at last known
  fix) / `individual_analyses` (RF, seat-grid approximation — flagged via
  `approximation` in the payload). `format=png` returns `image/png` bytes.

### /api/v1/digital-twin
- `GET /rooms` — rooms having snapshots (scoped)
- `GET /rooms/{room_id}` — latest snapshot state
- `GET /rooms/{room_id}/snapshots?limit` — snapshot index
- `GET /rooms/{room_id}/replay?since&until&hours_back` — journal records
  (see digital-twin.md replay guide)

### /api/v1/correlation
- `GET /incidents?kind&severity&status&limit` — persisted incidents
- `PATCH /incidents/{id}` — `{status: open|acknowledged|resolved}`
- `GET /patterns` — active sequence-pattern catalog
- `GET /graph?hours_back&limit` — correlation graph rebuilt from recent
  anomalies (`{nodes, edges}` for a force-graph)

### /api/v1/mlops (read-only — retraining is worker/CLI territory)
- `GET /status` — drift report + champions + recent runs
- `GET /models` — registry versions per model
- `GET /runs?name&limit` — experiment history

### /api/v1/lstm
- `GET /status` — flag, model dir, loadability, rule identity
- `GET /config` — loaded model configuration (or defaults)

## WebSocket events (Redis `devices:{client_id}`, new `type` values)

| type | payload core | emitted |
|---|---|---|
| `device.position` | x, y, confidence, error_m, speed, heading, method | latest fix per device per worker run |
| `device.trajectory` | TrajectoryStats dict | with each position batch |
| `device.risk.live` | risk, level, previous_level | on risk-level change |
| `device.heatmap` | scope summary (top hot cells) | per touched room per run |
| `device.digital_twin` | room_id, seq, counts (refresh hint — fetch state via REST) | per snapshot |
| `device.incident.correlated` | incident id/kind/pattern/devices/score/severity | per new incident |

The WS handler and V2 message types are untouched; clients opt in by
filtering on `type`.
