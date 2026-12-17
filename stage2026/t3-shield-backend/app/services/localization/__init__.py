"""Sensor-fusion localization layer (V3, Part 1+2).

Turns raw multi-source sensor frames (UWB / BLE / RSSI ranges + IMU) into
smoothed PositionEstimates and trajectory analytics. Pure compute — no
Mongo/Redis/FastAPI imports; bridges and workers own persistence.

Today every SensorFrame comes from the simulator; the day the firmware ships
real readings, only the frame-building bridge changes — every contract here
(SensorFrame in, PositionEstimate out) is designed as the future data
contract.
"""

from app.services.localization.filters import KalmanFilter2D
from app.services.localization.fusion import WeightedFusionEngine
from app.services.localization.models import (
    AnchorDef,
    FusedFix,
    IMUReading,
    LocalizationConfig,
    PositionEstimate,
    RadioReading,
    SensorFrame,
)
from app.services.localization.positioning import DefaultLocalizationEngine
from app.services.localization.simulator import RoomSimulator
from app.services.localization.trajectory import (
    Trajectory,
    TrajectoryAnalyzer,
    TrajectoryPoint,
    TrajectoryStats,
)

__all__ = [
    "AnchorDef",
    "DefaultLocalizationEngine",
    "FusedFix",
    "IMUReading",
    "KalmanFilter2D",
    "LocalizationConfig",
    "PositionEstimate",
    "RadioReading",
    "RoomSimulator",
    "SensorFrame",
    "Trajectory",
    "TrajectoryAnalyzer",
    "TrajectoryPoint",
    "TrajectoryStats",
    "WeightedFusionEngine",
]
