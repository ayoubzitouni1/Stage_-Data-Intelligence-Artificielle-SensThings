"""Trajectory reconstruction — per-device movement history and statistics.

Builds an ordered list of TrajectoryPoints from positioned telemetry and
derives movement statistics (total distance, average/max speed, coverage,
time still vs moving). Segments are cut on signal gaps: a 4-minute silence
means we DON'T know the path in between, so interpolating across it would
fabricate data — each contiguous run of samples is its own segment.
"""

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel

from app.services.anomaly.events import Position, TelemetryEvent


class TrajectoryPoint(BaseModel):
    t: datetime
    x: float
    y: float
    speed_mps: float | None = None


class TrajectorySegment(BaseModel):
    """A contiguous run of positioned samples (no gap > gap_cut_s inside)."""

    points: list[TrajectoryPoint] = []

    @property
    def start(self) -> datetime | None:
        return self.points[0].t if self.points else None

    @property
    def end(self) -> datetime | None:
        return self.points[-1].t if self.points else None


class TrajectoryStats(BaseModel):
    n_points: int = 0
    n_segments: int = 0
    total_distance_m: float = 0.0
    duration_s: float = 0.0
    avg_speed_mps: float | None = None
    max_speed_mps: float | None = None
    time_moving_s: float = 0.0
    time_still_s: float = 0.0
    bbox: dict | None = None  # {"x_min","y_min","x_max","y_max"} area covered


@dataclass
class DeviceTrajectory:
    device_id: str
    max_points: int = 2000
    segments: list[TrajectorySegment] = field(default_factory=list)
    _total_distance: float = 0.0
    _max_speed: float | None = None
    _time_moving: float = 0.0
    _time_still: float = 0.0

    def add(self, event: TelemetryEvent, speed_mps: float | None, gap_cut_s: float, still_eps_m: float) -> None:
        if event.position is None:
            return
        p = TrajectoryPoint(t=event.timestamp, x=event.position.x, y=event.position.y, speed_mps=speed_mps)

        seg = self.segments[-1] if self.segments else None
        if seg is None or (seg.points and (p.t - seg.points[-1].t).total_seconds() > gap_cut_s):
            seg = TrajectorySegment(points=[])
            self.segments.append(seg)

        if seg.points:
            last = seg.points[-1]
            dt = (p.t - last.t).total_seconds()
            dist = ((p.x - last.x) ** 2 + (p.y - last.y) ** 2) ** 0.5
            self._total_distance += dist
            if dt > 0:
                if dist > still_eps_m:
                    self._time_moving += dt
                else:
                    self._time_still += dt
        if speed_mps is not None:
            self._max_speed = speed_mps if self._max_speed is None else max(self._max_speed, speed_mps)

        seg.points.append(p)
        self._trim()

    def _trim(self) -> None:
        """Bound memory: drop oldest points/segments beyond max_points."""
        n = sum(len(s.points) for s in self.segments)
        while n > self.max_points and self.segments:
            head = self.segments[0]
            drop = min(len(head.points), n - self.max_points)
            head.points = head.points[drop:]
            n -= drop
            if not head.points:
                self.segments.pop(0)

    def stats(self) -> TrajectoryStats:
        pts = [p for s in self.segments for p in s.points]
        if not pts:
            return TrajectoryStats()
        duration = (pts[-1].t - pts[0].t).total_seconds()
        speeds = [p.speed_mps for p in pts if p.speed_mps is not None]
        return TrajectoryStats(
            n_points=len(pts),
            n_segments=len(self.segments),
            total_distance_m=round(self._total_distance, 2),
            duration_s=round(duration, 1),
            avg_speed_mps=round(sum(speeds) / len(speeds), 3) if speeds else None,
            max_speed_mps=round(self._max_speed, 3) if self._max_speed is not None else None,
            time_moving_s=round(self._time_moving, 1),
            time_still_s=round(self._time_still, 1),
            bbox={
                "x_min": min(p.x for p in pts), "y_min": min(p.y for p in pts),
                "x_max": max(p.x for p in pts), "y_max": max(p.y for p in pts),
            },
        )

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "segments": [
                [{"t": p.t.isoformat(), "x": p.x, "y": p.y, "speed": p.speed_mps} for p in s.points]
                for s in self.segments
            ],
            "stats": self.stats().model_dump(),
        }


class TrajectoryBuilder:
    """All device trajectories, fed by the pipeline event by event."""

    def __init__(self, gap_cut_s: float = 180.0, still_eps_m: float = 0.5, max_points: int = 2000):
        self.gap_cut_s = gap_cut_s
        self.still_eps_m = still_eps_m
        self.max_points = max_points
        self._trajectories: dict[str, DeviceTrajectory] = {}

    def add_event(self, event: TelemetryEvent, speed_mps: float | None = None) -> None:
        traj = self._trajectories.get(event.device_id)
        if traj is None:
            traj = DeviceTrajectory(device_id=event.device_id, max_points=self.max_points)
            self._trajectories[event.device_id] = traj
        traj.add(event, speed_mps, self.gap_cut_s, self.still_eps_m)

    def get(self, device_id: str) -> DeviceTrajectory | None:
        return self._trajectories.get(device_id)

    def device_ids(self) -> list[str]:
        return list(self._trajectories.keys())

    def remove(self, device_id: str) -> None:
        self._trajectories.pop(device_id, None)

    def clear(self) -> None:
        self._trajectories.clear()
