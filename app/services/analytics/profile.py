"""Behavioural profiling — what is NORMAL for each device.

One BehaviorProfile per device: online mean/variance per feature using
Welford's algorithm (numerically stable, O(1) memory — no sample storage,
so a profile over millions of events stays a few hundred bytes).

The profile answers: "how unusual is THIS value for THIS device?" via
z-scores — the foundation of both the UNUSUAL_BEHAVIOR tier and the
explanation layer ("vitesse 2.6 m/s, habitude 0.5 ± 0.1").

Profiles serialize to/from plain dicts → persisted as-is in Mongo
(behavior_profiles collection) or kept in memory (demo/tests).
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.services.analytics.features import FEATURE_NAMES, FeatureVector

# Features whose personal baseline is behaviourally meaningful. Constants
# (hour_sin…) and flags (healthy…) are excluded — a z-score on a 0/1 flag or
# on the clock encodes nothing about behaviour.
PROFILED_FEATURES: list[str] = [
    "speed_mps",
    "accel_mps2",
    "turn_deg",
    "gap_s",
    "distance_m",
    "stillness_s",
    "battery_delta",
    "temperature_c",
    "cpu_load",
]


@dataclass
class _Welford:
    count: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def update(self, x: float) -> None:
        self.count += 1
        delta = x - self.mean
        self.mean += delta / self.count
        self.m2 += delta * (x - self.mean)

    @property
    def std(self) -> float:
        if self.count < 2:
            return 0.0
        return (self.m2 / (self.count - 1)) ** 0.5

    def as_dict(self) -> dict:
        return {"count": self.count, "mean": self.mean, "m2": self.m2}

    @classmethod
    def from_dict(cls, d: dict) -> "_Welford":
        return cls(count=int(d.get("count", 0)), mean=float(d.get("mean", 0.0)), m2=float(d.get("m2", 0.0)))


@dataclass
class BehaviorProfile:
    device_id: str
    stats: dict = field(default_factory=dict)  # feature → _Welford
    n_events: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None

    def update(self, fv: FeatureVector) -> None:
        self.n_events += 1
        self.first_seen = self.first_seen or fv.timestamp
        self.last_seen = fv.timestamp
        for name in PROFILED_FEATURES:
            value = getattr(fv, name)
            if value is None:
                continue
            w = self.stats.get(name)
            if w is None:
                w = _Welford()
                self.stats[name] = w
            w.update(float(value))

    def zscore(self, feature: str, value: float) -> float | None:
        """How many std-devs `value` sits from this device's own baseline."""
        w = self.stats.get(feature)
        if w is None or w.count < 10 or w.std < 1e-9:
            return None
        return (value - w.mean) / w.std

    def deviations(self, fv: FeatureVector, min_abs_z: float = 2.0) -> list[dict]:
        """Features of fv that deviate from the profile, most deviant first."""
        out = []
        for name in PROFILED_FEATURES:
            value = getattr(fv, name)
            if value is None:
                continue
            z = self.zscore(name, float(value))
            if z is None or abs(z) < min_abs_z:
                continue
            w = self.stats[name]
            out.append({
                "feature": name,
                "value": round(float(value), 3),
                "baseline_mean": round(w.mean, 3),
                "baseline_std": round(w.std, 3),
                "z": round(z, 2),
            })
        out.sort(key=lambda d: abs(d["z"]), reverse=True)
        return out

    def is_mature(self, min_events: int = 30) -> bool:
        """Enough history to trust deviation-based signals (cold-start guard)."""
        return self.n_events >= min_events

    # ── Serialization (Mongo document body) ──

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "n_events": self.n_events,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "stats": {k: w.as_dict() for k, w in self.stats.items()},
        }

    @classmethod
    def from_dict(cls, d: dict) -> "BehaviorProfile":
        p = cls(device_id=d["device_id"])
        p.n_events = int(d.get("n_events", 0))
        p.first_seen = d.get("first_seen")
        p.last_seen = d.get("last_seen")
        p.stats = {k: _Welford.from_dict(v) for k, v in (d.get("stats") or {}).items()}
        return p


class ProfileStore:
    """In-memory profile registry (demo/tests). The Mongo-backed variant in
    anomaly_bridge upserts profile.as_dict() per device."""

    def __init__(self) -> None:
        self._profiles: dict[str, BehaviorProfile] = {}

    def get_or_create(self, device_id: str) -> BehaviorProfile:
        p = self._profiles.get(device_id)
        if p is None:
            p = BehaviorProfile(device_id=device_id)
            self._profiles[device_id] = p
        return p

    def get(self, device_id: str) -> BehaviorProfile | None:
        return self._profiles.get(device_id)

    def put(self, profile: BehaviorProfile) -> None:
        """Install a restored profile (warm-start from persistence)."""
        self._profiles[profile.device_id] = profile

    def all(self) -> list[BehaviorProfile]:
        return list(self._profiles.values())

    def remove(self, device_id: str) -> None:
        self._profiles.pop(device_id, None)

    def clear(self) -> None:
        self._profiles.clear()
