"""Trajectory model + analytics over filtered position estimates.

Consumes PositionEstimates (already smoothed — never raw fixes, so the
metrics don't sum sensor noise into fake distance) and derives the movement
statistics the anomaly/analytics layers and the dashboard need.
"""

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from app.services.localization.models import PositionEstimate


@dataclass(frozen=True)
class TrajectoryPoint:
    t: datetime
    x: float
    y: float
    speed_mps: float | None = None
    heading_deg: float | None = None
    confidence: float = 1.0


@dataclass
class Trajectory:
    """Bounded position history of one device."""

    device_id: str
    max_points: int = 2000
    points: deque = field(default_factory=lambda: deque(maxlen=2000))

    def __post_init__(self) -> None:
        self.points = deque(self.points, maxlen=self.max_points)

    def add(self, estimate: PositionEstimate) -> TrajectoryPoint:
        p = TrajectoryPoint(
            t=estimate.timestamp,
            x=estimate.position.x,
            y=estimate.position.y,
            speed_mps=estimate.speed_mps,
            heading_deg=estimate.heading_deg,
            confidence=estimate.confidence,
        )
        self.points.append(p)
        return p

    def __len__(self) -> int:
        return len(self.points)


@dataclass
class TrajectoryStats:
    device_id: str
    n_points: int = 0
    duration_s: float = 0.0
    distance_m: float = 0.0
    time_still_s: float = 0.0
    time_moving_s: float = 0.0
    speed_mean_mps: float = 0.0
    speed_max_mps: float = 0.0
    n_turns: int = 0
    total_turn_deg: float = 0.0
    sharpest_turn_deg: float = 0.0
    turn_angles_deg: list[float] = field(default_factory=list)
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # xmin,ymin,xmax,ymax

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "n_points": self.n_points,
            "duration_s": round(self.duration_s, 1),
            "distance_m": round(self.distance_m, 2),
            "time_still_s": round(self.time_still_s, 1),
            "time_moving_s": round(self.time_moving_s, 1),
            "speed_mean_mps": round(self.speed_mean_mps, 3),
            "speed_max_mps": round(self.speed_max_mps, 3),
            "n_turns": self.n_turns,
            "total_turn_deg": round(self.total_turn_deg, 1),
            "sharpest_turn_deg": round(self.sharpest_turn_deg, 1),
            "bbox": [round(v, 2) for v in self.bbox],
        }


class TrajectoryAnalyzer:
    """Derives TrajectoryStats from a Trajectory.

    still_speed_mps: below this, an interval counts as immobile.
    min_leg_m: legs shorter than this are noise — skipped for heading/turn
    computation so a standing person doesn't accumulate phantom turns.
    turn_threshold_deg: heading change (between consecutive real legs) that
    counts as a turn.
    """

    def __init__(
        self,
        still_speed_mps: float = 0.15,
        min_leg_m: float = 0.3,
        turn_threshold_deg: float = 35.0,
    ):
        self.still_speed_mps = still_speed_mps
        self.min_leg_m = min_leg_m
        self.turn_threshold_deg = turn_threshold_deg

    def analyze(self, trajectory: Trajectory) -> TrajectoryStats:
        pts = list(trajectory.points)
        stats = TrajectoryStats(device_id=trajectory.device_id, n_points=len(pts))
        if len(pts) < 2:
            if pts:
                stats.bbox = (pts[0].x, pts[0].y, pts[0].x, pts[0].y)
            return stats

        stats.duration_s = (pts[-1].t - pts[0].t).total_seconds()
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        stats.bbox = (min(xs), min(ys), max(xs), max(ys))

        speeds: list[float] = []
        last_heading: float | None = None
        for prev, cur in zip(pts, pts[1:]):
            dt = (cur.t - prev.t).total_seconds()
            leg = math.hypot(cur.x - prev.x, cur.y - prev.y)
            stats.distance_m += leg
            speed = (leg / dt) if dt > 0 else 0.0
            if dt > 0:
                speeds.append(speed)
                if speed < self.still_speed_mps:
                    stats.time_still_s += dt
                else:
                    stats.time_moving_s += dt

            if leg >= self.min_leg_m:
                heading = math.degrees(math.atan2(cur.y - prev.y, cur.x - prev.x))
                if last_heading is not None:
                    turn = abs((heading - last_heading + 180.0) % 360.0 - 180.0)
                    stats.total_turn_deg += turn
                    if turn >= self.turn_threshold_deg:
                        stats.n_turns += 1
                        stats.turn_angles_deg.append(round(turn, 1))
                        stats.sharpest_turn_deg = max(stats.sharpest_turn_deg, turn)
                last_heading = heading

        if speeds:
            stats.speed_mean_mps = sum(speeds) / len(speeds)
            stats.speed_max_mps = max(speeds)
        return stats
