"""Realistic sensor-frame simulator — the stand-in for tomorrow's firmware.

Produces (SensorFrame stream, ground-truth trace) pairs for a room with UWB
anchors and BLE beacons. The noise model is deliberately pessimistic-real:
  - UWB: gaussian sigma 0.3 m + occasional NLOS positive bias (body blocking)
  - BLE/RSSI: distance → path-loss dBm → gaussian 3 dB noise (so the error
    grows with distance exactly like real RSSI ranging)
  - dropouts: every reading can vanish; whole radio blackouts can be scripted
  - IMU: derived from true kinematics + noise + slow gyro bias drift

Deterministic under a seed — scenario tests rely on it.
"""

import math
import random
from datetime import datetime, timedelta

from app.services.localization.models import (
    AnchorDef,
    IMUReading,
    LocalizationConfig,
    RadioReading,
    SensorFrame,
)

Truth = list[tuple[datetime, float, float]]

PROFILES = ("static", "invigilator", "wanderer")


def default_anchors(width: float, height: float) -> list[AnchorDef]:
    """4 UWB corner anchors + 2 BLE mid-wall beacons — a realistic minimal kit."""
    return [
        AnchorDef(id="uwb-nw", x=0.0, y=height, kind="uwb"),
        AnchorDef(id="uwb-ne", x=width, y=height, kind="uwb"),
        AnchorDef(id="uwb-sw", x=0.0, y=0.0, kind="uwb"),
        AnchorDef(id="uwb-se", x=width, y=0.0, kind="uwb"),
        AnchorDef(id="ble-w", x=0.0, y=height / 2, kind="ble"),
        AnchorDef(id="ble-e", x=width, y=height / 2, kind="ble"),
    ]


class RoomSimulator:
    def __init__(
        self,
        config: LocalizationConfig | None = None,
        anchors: list[AnchorDef] | None = None,
        seed: int = 42,
        hz: float = 1.0,
        dropout_p: float = 0.05,
        nlos_p: float = 0.05,
    ):
        self.config = config or LocalizationConfig()
        self.anchors = anchors or default_anchors(self.config.room_width_m, self.config.room_height_m)
        self.rng = random.Random(seed)
        self.hz = hz
        self.dropout_p = dropout_p
        self.nlos_p = nlos_p

    # ── Ground-truth motion ──

    def _walk(self, profile: str, duration_s: float) -> list[tuple[float, float, float]]:
        """Returns (t_rel, x, y) at frame cadence. Waypoint follower with
        per-profile speed/pause characteristics."""
        cfg, rng = self.config, self.rng
        dt = 1.0 / self.hz
        margin = 0.5

        def rand_point() -> tuple[float, float]:
            return (
                rng.uniform(margin, cfg.room_width_m - margin),
                rng.uniform(margin, cfg.room_height_m - margin),
            )

        x, y = rand_point()
        if profile == "static":
            out = []
            for i in range(int(duration_s * self.hz)):
                # seated micro-movements: centimeter jitter
                out.append((i * dt, x + rng.gauss(0, 0.03), y + rng.gauss(0, 0.03)))
            return out

        speed_rng = (0.6, 1.2) if profile == "invigilator" else (0.3, 2.0)
        pause_rng = (2.0, 8.0) if profile == "invigilator" else (0.0, 20.0)

        out = []
        tx, ty = rand_point()
        speed = rng.uniform(*speed_rng)
        pause = 0.0
        t = 0.0
        while t < duration_s:
            if pause > 0:
                pause -= dt
            else:
                d = math.hypot(tx - x, ty - y)
                step = speed * dt
                if d <= step:  # waypoint reached → pick the next one
                    x, y = tx, ty
                    tx, ty = rand_point()
                    speed = rng.uniform(*speed_rng)
                    pause = rng.uniform(*pause_rng)
                else:
                    x += (tx - x) / d * step
                    y += (ty - y) / d * step
            out.append((t, x, y))
            t += dt
        return out

    # ── Sensor synthesis ──

    def _radio(self, x: float, y: float, blackout: bool) -> list[RadioReading]:
        cfg, rng = self.config, self.rng
        readings: list[RadioReading] = []
        if blackout:
            return readings
        for a in self.anchors:
            if rng.random() < self.dropout_p:
                continue
            d = math.hypot(x - a.x, y - a.y)
            if a.kind == "uwb":
                noisy = d + rng.gauss(0, 0.3)
                if rng.random() < self.nlos_p:  # body-blocked path → positive bias
                    noisy += rng.uniform(0.5, 1.5)
                readings.append(RadioReading(anchor_id=a.id, source="uwb", distance_m=max(noisy, 0.05)))
            else:
                rssi = (
                    cfg.tx_power_dbm_at_1m
                    - 10.0 * cfg.path_loss_exponent * math.log10(max(d, 0.1))
                    + rng.gauss(0, 3.0)
                )
                readings.append(RadioReading(anchor_id=a.id, source=a.kind, rssi_dbm=rssi))
        return readings

    def generate(
        self,
        device_id: str,
        duration_s: float = 120.0,
        profile: str = "invigilator",
        start: datetime | None = None,
        blackouts: list[tuple[float, float]] | None = None,
        client_id: str = "sim-client",
        org_unit_id: str | None = "sim-room",
    ) -> tuple[list[SensorFrame], Truth]:
        """Simulate one device. blackouts = [(t_from, t_to)] with NO radio at
        all (IMU keeps running) — the dead-reckoning test scenario."""
        if profile not in PROFILES:
            raise ValueError(f"Profil inconnu '{profile}' — choix: {PROFILES}")
        start = start or datetime(2026, 1, 15, 9, 0, 0)
        trace = self._walk(profile, duration_s)
        blackouts = blackouts or []
        rng = self.rng

        frames: list[SensorFrame] = []
        truth: Truth = []
        gyro_bias = rng.gauss(0, 0.5)
        prev_xy: tuple[float, float] | None = None
        prev_heading: float | None = None
        prev_speed = 0.0
        dt = 1.0 / self.hz

        for t_rel, x, y in trace:
            ts = start + timedelta(seconds=t_rel)
            truth.append((ts, x, y))
            in_blackout = any(f <= t_rel < to for f, to in blackouts)

            speed = heading = None
            if prev_xy is not None:
                step = math.hypot(x - prev_xy[0], y - prev_xy[1])
                speed = step / dt
                if step > 0.02:
                    heading = math.degrees(math.atan2(y - prev_xy[1], x - prev_xy[0]))
            accel = ((speed or 0.0) - prev_speed) / dt
            gyro = 0.0
            if heading is not None and prev_heading is not None:
                gyro = ((heading - prev_heading + 180.0) % 360.0 - 180.0) / dt
            gyro_bias += self.rng.gauss(0, 0.02)  # slow drift

            frames.append(
                SensorFrame(
                    device_id=device_id,
                    client_id=client_id,
                    org_unit_id=org_unit_id,
                    timestamp=ts,
                    radio=self._radio(x, y, in_blackout),
                    imu=IMUReading(
                        accel_mps2=accel + self.rng.gauss(0, 0.05),
                        gyro_dps=gyro + gyro_bias + self.rng.gauss(0, 0.3),
                        heading_deg=None,
                    ),
                )
            )
            prev_xy = (x, y)
            prev_heading = heading if heading is not None else prev_heading
            prev_speed = speed or 0.0

        return frames, truth
