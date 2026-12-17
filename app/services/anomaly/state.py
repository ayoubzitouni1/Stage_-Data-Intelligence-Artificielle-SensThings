"""Per-device in-memory state: sliding windows + derived motion metrics.

The engine keeps one DeviceState per device_id. Every incoming event updates
the state and produces an EventMetrics snapshot (dt, distance, speed, heading,
turn) that rules consume — so each metric is computed exactly once per event.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from app.services.anomaly.config import AnomalyEngineConfig
from app.services.anomaly.events import Position, TelemetryEvent
from app.services.anomaly.geometry import angle_diff_deg, distance_m, heading_deg, speed_mps


@dataclass
class EventMetrics:
    """Derived metrics between the previous event and the current one."""

    dt_s: float | None = None          # time since previous event (None on first event)
    gap_s: float | None = None         # alias of dt_s, kept explicit for connectivity rules
    distance_m: float | None = None    # displacement (needs position on both events)
    speed_mps: float | None = None
    heading_deg: float | None = None
    turn_deg: float | None = None      # |heading change| vs previous leg
    moved: bool | None = None          # displacement > epsilon, or firmware mobile flag


@dataclass
class DeviceState:
    device_id: str
    events: deque = field(default_factory=lambda: deque(maxlen=500))
    last_event: TelemetryEvent | None = None
    last_seen: datetime | None = None

    # Motion tracking
    last_position: Position | None = None
    last_position_at: datetime | None = None
    last_heading_deg: float | None = None
    last_moved_at: datetime | None = None  # last PROOF of movement
    speed_samples: deque = field(default_factory=lambda: deque(maxlen=200))

    # Rule bookkeeping
    flagged_offline: bool = False
    flagged_immobile: bool = False
    cooldowns: dict = field(default_factory=dict)  # rule_id → last emission datetime

    # Metrics of the most recent event — consumed by the analytics layer
    # (feature extraction) so derived motion values are computed exactly once.
    last_metrics: EventMetrics | None = None

    def add_event(self, event: TelemetryEvent, config: AnomalyEngineConfig) -> EventMetrics:
        """Ingest one event; return the derived metrics for the rules."""
        m = EventMetrics()
        prev = self.last_event

        if prev is not None:
            dt = (event.timestamp - prev.timestamp).total_seconds()
            m.dt_s = dt
            m.gap_s = dt

        # ── Motion metrics (only when both samples carry a position) ──
        if event.position is not None:
            if self.last_position is not None and self.last_position_at is not None:
                dt_pos = (event.timestamp - self.last_position_at).total_seconds()
                m.distance_m = distance_m(self.last_position, event.position)
                if dt_pos >= config.min_dt_s:
                    m.speed_mps = speed_mps(self.last_position, event.position, dt_pos)
                    h = heading_deg(self.last_position, event.position)
                    m.heading_deg = h
                    if h is not None and self.last_heading_deg is not None:
                        m.turn_deg = angle_diff_deg(self.last_heading_deg, h)
                    if h is not None:
                        self.last_heading_deg = h
                m.moved = m.distance_m > config.immobility_epsilon_m
            self.last_position = event.position
            self.last_position_at = event.timestamp

        # Firmware mobile flag is a movement proof when no position is available.
        if m.moved is None and event.mobile is not None:
            m.moved = event.mobile

        if m.moved:
            self.last_moved_at = event.timestamp
            self.flagged_immobile = False
        elif self.last_moved_at is None:
            # First sighting: start the immobility clock now, not at epoch.
            self.last_moved_at = event.timestamp

        if m.speed_mps is not None:
            self.speed_samples.append(m.speed_mps)

        self.events.append(event)
        self.last_event = event
        self.last_seen = event.timestamp
        # Any event proves the device is back — offline flag resets so the
        # DEVICE_OFFLINE sweep can fire again on the next silence.
        self.flagged_offline = False
        self.last_metrics = m
        return m

    # ── Baseline helpers (used by the behaviour rule) ──

    def speed_baseline(self) -> tuple[float, float] | None:
        """(mean, std) of the device's own speed history; None if not enough data."""
        n = len(self.speed_samples)
        if n < 2:
            return None
        mean = sum(self.speed_samples) / n
        var = sum((s - mean) ** 2 for s in self.speed_samples) / (n - 1)
        return mean, var**0.5


class DeviceStateStore:
    """All device states, keyed by device_id. Plain dict — single event loop."""

    def __init__(self, config: AnomalyEngineConfig):
        self._config = config
        self._states: dict[str, DeviceState] = {}

    def get_or_create(self, device_id: str) -> DeviceState:
        state = self._states.get(device_id)
        if state is None:
            state = DeviceState(
                device_id=device_id,
                events=deque(maxlen=self._config.state_window_size),
                speed_samples=deque(maxlen=self._config.baseline_window),
            )
            self._states[device_id] = state
        return state

    def get(self, device_id: str) -> DeviceState | None:
        return self._states.get(device_id)

    def all_states(self) -> list[DeviceState]:
        return list(self._states.values())

    def remove(self, device_id: str) -> None:
        self._states.pop(device_id, None)

    def clear(self) -> None:
        self._states.clear()
