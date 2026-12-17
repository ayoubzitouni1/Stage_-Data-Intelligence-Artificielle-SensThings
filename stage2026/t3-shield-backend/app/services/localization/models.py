"""Data contracts of the localization layer — pure Pydantic, no Beanie.

SensorFrame is the ONLY input format of the localization engine. It is
deliberately a superset of what each radio source can provide so the future
firmware payload maps 1:1 onto it; until then RoomSimulator fabricates frames
with realistic noise. PositionEstimate is the ONLY output format — it carries
everything downstream consumers need (position, confidence, error, kinematics)
so none of them ever re-derives motion from raw sensors.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.services.anomaly.events import Position

SourceKind = Literal["uwb", "ble", "rssi"]

# 1-sigma range error per radio technology, in meters. UWB two-way ranging is
# decimeter-grade; BLE/RSSI path-loss ranging is meter-grade at best. These
# defaults drive the inverse-variance weights in the fusion engine.
DEFAULT_SIGMA_M: dict[str, float] = {"uwb": 0.3, "ble": 2.0, "rssi": 4.0}


class AnchorDef(BaseModel):
    """A fixed radio anchor (UWB node, BLE beacon, RF receiver) in the room
    plan, meters, same origin as Position."""

    id: str
    x: float
    y: float
    kind: SourceKind = "uwb"


class RadioReading(BaseModel):
    """One range-ish observation from one anchor.

    UWB reports a distance directly (two-way ranging). BLE/RSSI report a
    received power that the fusion layer converts to a distance through the
    log-distance path-loss model. Exactly one of distance_m / rssi_dbm is
    expected per reading; a reading carrying neither is ignored.
    """

    anchor_id: str
    source: SourceKind
    distance_m: float | None = None
    rssi_dbm: float | None = None
    quality: float | None = Field(default=None, ge=0.0, le=1.0)  # link quality, scales the weight


class IMUReading(BaseModel):
    """Body-frame inertial sample: forward acceleration + yaw rate.

    The simulator (and later the firmware) pre-integrates raw IMU bursts to
    the frame cadence, so one reading per frame is enough for dead reckoning.
    """

    accel_mps2: float = 0.0       # forward acceleration
    gyro_dps: float = 0.0         # yaw rate, degrees/second
    heading_deg: float | None = None  # absolute heading if a magnetometer provides it


class SensorFrame(BaseModel):
    """One synchronized sensor snapshot for one device."""

    device_id: str
    client_id: str = ""
    org_unit_id: str | None = None
    timestamp: datetime
    radio: list[RadioReading] = Field(default_factory=list)
    imu: IMUReading | None = None


class FusedFix(BaseModel):
    """Raw multilateration output, before any temporal filtering."""

    x: float
    y: float
    error_m: float                 # 1-sigma horizontal error estimate
    confidence: float = Field(ge=0.0, le=1.0)
    sources: list[str] = Field(default_factory=list)  # source kinds that contributed
    n_anchors: int = 0
    residual_m: float = 0.0        # weighted RMS of range residuals


class PositionEstimate(BaseModel):
    """The localization engine's output — the V3 position contract."""

    device_id: str
    timestamp: datetime
    position: Position
    confidence: float = Field(ge=0.0, le=1.0)
    error_m: float                 # 1-sigma error after filtering
    accuracy_m: float              # 95% circular error bound (≈ 2·error_m)
    heading_deg: float | None = None
    speed_mps: float | None = None
    accel_mps2: float | None = None
    method: Literal["fusion", "fusion+kalman", "dead_reckoning"] = "fusion"
    sources: list[str] = Field(default_factory=list)


class LocalizationConfig(BaseModel):
    """Tuning knobs of the localization engine. All defaults are sized for an
    exam room a few tens of meters across with ~1 Hz frames."""

    room_width_m: float = 20.0
    room_height_m: float = 12.0
    kalman_enabled: bool = True
    process_noise: float = 0.6         # CV-model acceleration noise (m/s²)
    sigma_m: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_SIGMA_M))
    min_anchors: int = 3               # below this, no multilateration
    max_speed_mps: float = 4.0         # gating: faster fixes are rejected as glitches
    dead_reckoning_max_s: float = 10.0  # give up DR after this long without a radio fix
    # Log-distance path-loss parameters used to invert RSSI → distance.
    path_loss_exponent: float = 2.2
    tx_power_dbm_at_1m: float = -45.0
