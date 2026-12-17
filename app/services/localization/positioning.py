"""DefaultLocalizationEngine — frames in, filtered PositionEstimates out.

Pipeline per frame:
    SensorFrame ─► WeightedFusionEngine (instantaneous fix)
                 ─► gating (physically impossible jumps rejected)
                 ─► Kalman predict/update  (KALMAN_ENABLED; else raw fix)
                 ─► dead reckoning when radio drops (IMU-rotated CV extrapolation)
                 ─► room-bounds clamp ─► kinematics (speed/heading/accel)

The engine owns one KalmanFilter2D per device. It is synchronous, pure and
deterministic — the worker/bridge layer decides where frames come from and
where estimates go.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

from app.services.anomaly.events import Position
from app.services.localization.filters import KalmanFilter2D
from app.services.localization.fusion import WeightedFusionEngine
from app.services.localization.interfaces import SensorFusionEngine, StateEstimator
from app.services.localization.models import (
    AnchorDef,
    LocalizationConfig,
    PositionEstimate,
    SensorFrame,
)


@dataclass
class _DeviceTrack:
    filter: StateEstimator
    last_ts: datetime | None = None
    last_radio_ts: datetime | None = None
    last_speed: float | None = None
    last_heading: float | None = None
    estimates: int = 0


class DefaultLocalizationEngine:
    """LocalizationEngine implementation (see interfaces.py)."""

    def __init__(
        self,
        anchors: list[AnchorDef],
        config: LocalizationConfig | None = None,
        fusion: SensorFusionEngine | None = None,
        estimator_factory=None,
    ):
        self.config = config or LocalizationConfig()
        self.anchors = list(anchors)
        self.fusion = fusion or WeightedFusionEngine(self.config)
        self._estimator_factory = estimator_factory or (
            lambda: KalmanFilter2D(process_noise=self.config.process_noise)
        )
        self._tracks: dict[str, _DeviceTrack] = {}

    # ── Device state ──

    def _track(self, device_id: str) -> _DeviceTrack:
        t = self._tracks.get(device_id)
        if t is None:
            t = _DeviceTrack(filter=self._estimator_factory())
            self._tracks[device_id] = t
        return t

    def reset_device(self, device_id: str) -> None:
        self._tracks.pop(device_id, None)

    def reset(self) -> None:
        self._tracks.clear()

    # ── Main entry ──

    def process(self, frame: SensorFrame) -> PositionEstimate | None:
        cfg = self.config
        track = self._track(frame.device_id)
        dt = (
            (frame.timestamp - track.last_ts).total_seconds()
            if track.last_ts is not None
            else 0.0
        )
        if dt < 0:  # out-of-order frame — drop rather than corrupt the filter
            return None

        fix = self.fusion.fuse(frame, self.anchors)

        # Gating: a fix implying an impossible jump is a multipath glitch.
        if fix is not None and track.filter.initialized and dt > 0:
            px, py, _, _ = track.filter.state
            implied_speed = math.hypot(fix.x - px, fix.y - py) / dt
            if implied_speed > cfg.max_speed_mps * 2.5:
                fix = None

        method = "fusion"
        if fix is not None:
            if cfg.kalman_enabled:
                track.filter.predict(dt)
                track.filter.update(fix.x, fix.y, fix.error_m)
                method = "fusion+kalman"
                x, y, vx, vy = track.filter.state
                error = min(fix.error_m, track.filter.position_sigma_m) or fix.error_m
            else:
                if not track.filter.initialized:
                    track.filter.initialize(fix.x, fix.y, fix.error_m)
                x, y, vx, vy = fix.x, fix.y, 0.0, 0.0
                error = fix.error_m
            confidence = fix.confidence
            sources = fix.sources
            track.last_radio_ts = frame.timestamp
        else:
            # Dead reckoning: only meaningful with an initialized filter and a
            # recent radio fix. IMU yaw rate rotates the velocity so turns
            # survive radio dropouts; without IMU it's pure CV extrapolation.
            if not track.filter.initialized or track.last_radio_ts is None:
                track.last_ts = frame.timestamp
                return None
            silence = (frame.timestamp - track.last_radio_ts).total_seconds()
            if silence > cfg.dead_reckoning_max_s:
                track.last_ts = frame.timestamp
                return None
            if frame.imu is not None and dt > 0 and isinstance(track.filter, KalmanFilter2D):
                yaw = math.radians(frame.imu.gyro_dps) * dt
                fx, fy = track.filter._x, track.filter._y
                vx0, vy0 = fx.v, fy.v
                fx.v = vx0 * math.cos(yaw) - vy0 * math.sin(yaw)
                fy.v = vx0 * math.sin(yaw) + vy0 * math.cos(yaw)
            track.filter.predict(dt)
            x, y, vx, vy = track.filter.state
            error = track.filter.position_sigma_m
            confidence = max(0.05, 0.5 * (1.0 - silence / cfg.dead_reckoning_max_s))
            sources = ["imu"] if frame.imu is not None else []
            method = "dead_reckoning"

        # Physical clamp — a device cannot leave the room plan.
        x = min(max(x, 0.0), cfg.room_width_m)
        y = min(max(y, 0.0), cfg.room_height_m)

        speed = math.hypot(vx, vy) if cfg.kalman_enabled else None
        heading = None
        if speed is not None and speed > 0.15:
            heading = math.degrees(math.atan2(vy, vx)) % 360.0
            track.last_heading = heading
        elif track.last_heading is not None:
            heading = track.last_heading
        accel = None
        if speed is not None and track.last_speed is not None and dt > 0:
            accel = (speed - track.last_speed) / dt

        track.last_speed = speed
        track.last_ts = frame.timestamp
        track.estimates += 1

        error_r = round(max(error, 0.01), 3)
        return PositionEstimate(
            device_id=frame.device_id,
            timestamp=frame.timestamp,
            position=Position(x=round(x, 3), y=round(y, 3)),
            confidence=round(min(max(confidence, 0.0), 1.0), 3),
            error_m=error_r,
            accuracy_m=round(error_r * 2.0, 3),
            heading_deg=round(heading, 1) if heading is not None else None,
            speed_mps=round(speed, 3) if speed is not None else None,
            accel_mps2=round(accel, 3) if accel is not None else None,
            method=method,
            sources=sources,
        )
