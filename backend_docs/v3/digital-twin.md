# Digital Twin & Replay

Package: `app/services/analytics/digital_twin/` (V3 Part 8). Pure compute.

## Model

`DigitalTwin` holds one `Room` per org_unit: zones, `TwinDevice`s (position,
confidence, battery, risk level, candidate/seat, bounded path of 300
points), bounded incident list. The **apply methods are the single write
path**: `apply_position` (PositionEstimate), `apply_telemetry`
(TelemetryEvent), `apply_anomaly` / `apply_incident`, `apply_risk`,
`assign_candidate`. State time = event time — the twin never reads the wall
clock, so live and replay agree exactly.

`state(room_id)` returns a JSON-safe dict (the API/WS payload).
`snapshot(room_id)` returns a sequenced `TwinSnapshot`; the worker persists
one per room every `TWIN_SNAPSHOT_INTERVAL_SECONDS` into `twin_snapshots`.

## Journal & replay

Every apply (when `record=True`) appends a `TwinEvent` to the journal.
`ReplayEngine(journal)` re-applies those SAME events through the SAME twin
code — no second interpretation, no divergence. Transport controls:

| Control | Semantics |
|---|---|
| `play()` / `pause()` | gate the simulated clock |
| `set_speed(x)` | `advance(dt)` moves the clock by `dt·x` |
| `advance(real_dt_s)` | apply all events due at the new clock; returns room states |
| `step(n)` | frame-by-frame, ignores the clock |
| `seek(t)` | **any direction** — deterministic rebuild from the start (journals are session-sized; rebuild is ms) |
| `seek_start()` / `seek_end()` | convenience |

## Replay guide (frontend / demo)

1. `GET /api/v1/digital-twin/rooms/{room_id}/replay?since=…&until=…` returns
   journal records (positions + anomalies reconstructed from
   `position_fixes` + `anomalies` — the twin's persisted sources).
2. Feed them to a client-side player, or server-side:
   `ReplayEngine(DigitalTwin.import_journal(records))`.
3. Drive `advance(dt)` from your render loop (e.g. every 100 ms with
   speed 4 → 0.4 s of session per tick); render `state(room_id)`.
4. Scrub bar = `seek(t)`; backward scrubbing is exact (rebuild), the risk
   level and incidents "un-happen" as expected.

Live view = the same rendering fed by `GET /rooms/{room_id}` (latest
snapshot) plus WS `device.position` / `device.digital_twin` refresh hints.
