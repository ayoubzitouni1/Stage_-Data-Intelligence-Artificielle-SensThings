# Localization — sensor fusion, Kalman, trajectory

Package: `app/services/localization/` (V3 Parts 1+2). Pure compute.

## Contracts

- **Input** `SensorFrame`: one synchronized snapshot per device — radio
  readings (`uwb` distance / `ble`+`rssi` received power) + one pre-integrated
  IMU sample. This is the future firmware payload; today `RoomSimulator`
  (or `localization_bridge.SimulatedFrameSource` in the worker) fabricates it.
- **Output** `PositionEstimate`: position (meters, room plan — the same
  `Position` type the anomaly rules consume), confidence [0,1], `error_m`
  (1σ), `accuracy_m` (95% ≈ 2σ), heading, speed, acceleration, method
  (`fusion` | `fusion+kalman` | `dead_reckoning`), contributing sources.

## Fusion (`fusion.py`)

Per-source ranges (UWB direct; BLE/RSSI via inverted log-distance path loss
`d = 10^((P₁ₘ − RSSI)/(10n))`) are fed to one weighted least-squares
multilateration, weights `1/σ²` with σ = 0.3 m (UWB) / 2 m (BLE) / 4 m
(RSSI, inflated with distance). The most trusted range anchors the
linearization. Outputs carry the weighted residual RMS — the honesty metric.
Fewer than `min_anchors` (3) usable ranges → no fix (the engine falls back
to dead reckoning).

## Filtering (`filters.py`)

Constant-velocity Kalman filter, factored into two decoupled (p,v) axis
filters (exact with isotropic noise; keeps the algebra 2×2 and
dependency-free). `process_noise` 0.6 m/s² ≈ a walking person.
Extension point: `interfaces.StateEstimator` — an EKF/UKF/particle filter is
a drop-in replacement via `DefaultLocalizationEngine(estimator_factory=…)`.

## Engine (`positioning.py`)

Per frame: fuse → **gate** (a fix implying > 2.5× max speed is a multipath
glitch → rejected) → Kalman predict/update (`KALMAN_ENABLED`) → room-bounds
clamp → kinematics. Radio blackout → **dead reckoning**: CV extrapolation
with IMU yaw-rate rotating the velocity, confidence decaying, abandoned
after `dead_reckoning_max_s` (10 s).

## Trajectory (`trajectory.py`)

`TrajectoryAnalyzer` over filtered estimates: distance, still/moving time
(threshold 0.15 m/s), mean/max speed, turns (heading change ≥ 35° between
legs ≥ 0.3 m — short legs are noise, not turns), sharpest turn, bbox.
Consumed by the worker (WS `device.trajectory`) and `GET /api/v1/trajectory`.

## Simulator & evaluation

`RoomSimulator`: waypoint walks (static / invigilator / wanderer), UWB noise
σ0.3 + occasional NLOS bias, RSSI 3 dB noise, dropouts, scriptable
blackouts, IMU with gyro bias drift. Deterministic under a seed.
`evaluation.py`: RMSE / mean / CEP50 / CEP95 vs ground truth. Measured on
the default room: **RMSE < 1 m with Kalman ON**, Kalman ≤ raw fusion.

## Turning it on

```
LOCALIZATION_ENABLED=true      # master switch (worker)
KALMAN_ENABLED=true            # smoothing (default true)
LOCALIZATION_ROOM_WIDTH_M=20   # until per-room dimensions exist
LOCALIZATION_ROOM_HEIGHT_M=12
```

Swap to real firmware data = reimplement `SimulatedFrameSource.frame_for`
in `app/services/localization_bridge.py` from the ingestion payload. Nothing
else changes.
