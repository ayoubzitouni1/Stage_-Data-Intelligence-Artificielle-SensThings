"""Ports of the localization hexagon.

Three seams, so every stage is swappable independently:
  PositionSource      — where frames come from (simulator today, firmware bridge tomorrow)
  SensorFusionEngine  — frames → instantaneous fixes (multilateration strategy)
  LocalizationEngine  — frames → filtered PositionEstimates (adds time: filtering, DR, kinematics)

Protocols (structural typing) rather than ABCs: implementations stay free of
inheritance coupling, and tests can pass plain fakes.
"""

from datetime import datetime
from typing import Protocol, runtime_checkable

from app.services.localization.models import (
    AnchorDef,
    FusedFix,
    PositionEstimate,
    SensorFrame,
)


@runtime_checkable
class PositionSource(Protocol):
    """Provides sensor frames in chronological order."""

    def fetch_frames(
        self, since: datetime, until: datetime, limit: int = 500
    ) -> list[SensorFrame]: ...


@runtime_checkable
class SensorFusionEngine(Protocol):
    """Stateless: one frame + anchor map → one instantaneous fix (or None)."""

    def fuse(self, frame: SensorFrame, anchors: list[AnchorDef]) -> FusedFix | None: ...


@runtime_checkable
class LocalizationEngine(Protocol):
    """Stateful per-device: consumes frames over time, emits estimates."""

    def process(self, frame: SensorFrame) -> PositionEstimate | None: ...

    def reset_device(self, device_id: str) -> None: ...


@runtime_checkable
class StateEstimator(Protocol):
    """Temporal filter contract (Kalman today; EKF/UKF/particle later).

    State is planar position + velocity. update() takes a position
    measurement with its 1-sigma error; predict() advances the state dt
    seconds. Implementations must tolerate irregular dt.
    """

    def predict(self, dt_s: float) -> None: ...

    def update(self, x: float, y: float, sigma_m: float) -> None: ...

    @property
    def state(self) -> tuple[float, float, float, float]:
        """(x, y, vx, vy)"""
        ...

    @property
    def position_sigma_m(self) -> float:
        """Current 1-sigma position uncertainty."""
        ...
