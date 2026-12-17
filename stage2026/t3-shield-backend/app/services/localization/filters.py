"""Temporal filtering — Kalman filter, constant-velocity model.

Why a CV Kalman and not EKF/UKF/particle: at ~1 Hz indoor fixes and walking
speeds the motion model is linear and the measurement (a fused x/y fix) is
already in state space, so the plain Kalman filter is optimal — the fancier
filters only pay off with nonlinear observation models (raw ranges) or
multimodal ambiguity. They can be added later as StateEstimator
implementations without touching the engine (see interfaces.StateEstimator).

Implementation choice: two decoupled 1-D filters (x,vx) and (y,vy) instead of
one 4-D filter. With isotropic measurement noise and a diagonal process model
the 4-D filter factors exactly into these two 2-D ones — same math, but 2×2
matrix algebra stays readable and dependency-free (no numpy in the hot path).
"""

from dataclasses import dataclass, field


@dataclass
class _Axis1D:
    """Kalman filter on one axis: state (p, v), measurement p."""

    q: float                      # white-noise acceleration spectral density (m/s²)²
    p_: float = 0.0               # position
    v: float = 0.0                # velocity
    # Covariance [[P00, P01], [P01, P11]] — starts huge: "position unknown".
    P00: float = 100.0
    P01: float = 0.0
    P11: float = 10.0

    def predict(self, dt: float) -> None:
        # x' = F x with F = [[1, dt], [0, 1]]
        self.p_ += self.v * dt
        # P' = F P Fᵀ + Q  (discrete white-noise acceleration Q)
        dt2, dt3, dt4 = dt * dt, dt**3, dt**4
        P00, P01, P11 = self.P00, self.P01, self.P11
        self.P00 = P00 + 2 * dt * P01 + dt2 * P11 + self.q * dt4 / 4
        self.P01 = P01 + dt * P11 + self.q * dt3 / 2
        self.P11 = P11 + self.q * dt2

    def update(self, z: float, r: float) -> None:
        # Innovation with H = [1, 0]
        y = z - self.p_
        s = self.P00 + r
        if s <= 0:
            return
        k0 = self.P00 / s
        k1 = self.P01 / s
        self.p_ += k0 * y
        self.v += k1 * y
        # Joseph-free covariance update (standard form, s > 0 guards stability)
        P00, P01, P11 = self.P00, self.P01, self.P11
        self.P00 = (1 - k0) * P00
        self.P01 = (1 - k0) * P01
        self.P11 = P11 - k1 * P01


@dataclass
class KalmanFilter2D:
    """Planar constant-velocity Kalman filter (StateEstimator implementation).

    process_noise is the assumed acceleration magnitude of the target (m/s²);
    0.6 suits a walking person (starts, stops, direction changes).
    """

    process_noise: float = 0.6
    initialized: bool = False
    _x: _Axis1D = field(default_factory=lambda: _Axis1D(q=0.36))
    _y: _Axis1D = field(default_factory=lambda: _Axis1D(q=0.36))

    def __post_init__(self) -> None:
        q = self.process_noise * self.process_noise
        self._x = _Axis1D(q=q)
        self._y = _Axis1D(q=q)

    def initialize(self, x: float, y: float, sigma_m: float) -> None:
        for axis, value in ((self._x, x), (self._y, y)):
            axis.p_ = value
            axis.v = 0.0
            axis.P00 = sigma_m * sigma_m
            axis.P01 = 0.0
            axis.P11 = 4.0  # velocity unknown but bounded (walking)
        self.initialized = True

    def predict(self, dt_s: float) -> None:
        if not self.initialized or dt_s <= 0:
            return
        self._x.predict(dt_s)
        self._y.predict(dt_s)

    def update(self, x: float, y: float, sigma_m: float) -> None:
        if not self.initialized:
            self.initialize(x, y, sigma_m)
            return
        r = max(sigma_m, 1e-3) ** 2
        self._x.update(x, r)
        self._y.update(y, r)

    @property
    def state(self) -> tuple[float, float, float, float]:
        return self._x.p_, self._y.p_, self._x.v, self._y.v

    @property
    def position_sigma_m(self) -> float:
        # Combined 1-sigma horizontal error from both axis variances.
        return max(self._x.P00, 0.0) ** 0.5 * 0.5 + max(self._y.P00, 0.0) ** 0.5 * 0.5

    @property
    def speed_mps(self) -> float:
        return (self._x.v**2 + self._y.v**2) ** 0.5
