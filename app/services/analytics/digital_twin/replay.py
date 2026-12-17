"""ReplayEngine — deterministic session playback over a twin journal.

Design: replay re-applies the SAME TwinEvents through the SAME DigitalTwin
apply methods that built the live state — there is no second interpretation
of events, so live state and replayed state cannot diverge.

Time model: the engine holds a simulated clock. advance(real_dt_s) moves it
by real_dt_s × speed and applies every journal event with t ≤ clock. Callers
(demo UI, API streaming loop) decide how often to call advance() — the engine
itself never reads the wall clock, which keeps it fully testable and
speed-exact. seek() rebuilds from the start: journals are session-sized
(bounded), so a rebuild is milliseconds, and it makes backward navigation
trivially correct instead of requiring inverse operations.
"""

from datetime import datetime, timedelta

from app.services.analytics.digital_twin.models import Incident, TwinEvent
from app.services.analytics.digital_twin.twin import DigitalTwin
from app.services.anomaly.events import Position
from app.services.localization.models import PositionEstimate


class ReplayEngine:
    def __init__(self, journal: list[TwinEvent]):
        self._journal = sorted(journal, key=lambda e: e.t)
        self._twin = DigitalTwin(record=False)  # replay must not re-journal
        self._cursor = 0
        self._speed = 1.0
        self._playing = False
        self._clock: datetime | None = self._journal[0].t if self._journal else None

    # ── Transport controls ──

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def clock(self) -> datetime | None:
        return self._clock

    @property
    def progress(self) -> float:
        """0..1 fraction of journal events applied."""
        return self._cursor / len(self._journal) if self._journal else 1.0

    def play(self) -> None:
        self._playing = True

    def pause(self) -> None:
        self._playing = False

    def set_speed(self, speed: float) -> None:
        if speed <= 0:
            raise ValueError("La vitesse de relecture doit être > 0")
        self._speed = speed

    def advance(self, real_dt_s: float) -> dict:
        """Advance the simulated clock (if playing) and apply due events.
        Returns the current state of every room."""
        if self._playing and self._clock is not None:
            self._clock += timedelta(seconds=real_dt_s * self._speed)
            self._apply_due()
        return self.states()

    def step(self, n: int = 1) -> dict:
        """Apply the next n events regardless of clock (frame-by-frame mode)."""
        for _ in range(n):
            if self._cursor >= len(self._journal):
                break
            event = self._journal[self._cursor]
            self._apply(event)
            self._cursor += 1
            self._clock = event.t
        return self.states()

    def seek(self, target: datetime) -> dict:
        """Jump to any point — forward OR backward — by deterministic rebuild."""
        self._twin = DigitalTwin(record=False)
        self._cursor = 0
        self._clock = target
        self._apply_due()
        return self.states()

    def seek_start(self) -> dict:
        if self._journal:
            return self.seek(self._journal[0].t - timedelta(seconds=1))
        return self.states()

    def seek_end(self) -> dict:
        if self._journal:
            return self.seek(self._journal[-1].t)
        return self.states()

    # ── Event application ──

    def _apply_due(self) -> None:
        while self._cursor < len(self._journal) and self._journal[self._cursor].t <= self._clock:
            self._apply(self._journal[self._cursor])
            self._cursor += 1

    def _apply(self, event: TwinEvent) -> None:
        if event.kind == "position":
            self._twin.apply_position(
                event.room_id, PositionEstimate.model_validate(event.payload)
            )
        elif event.kind == "anomaly":
            self._twin.apply_incident(event.room_id, Incident.model_validate(event.payload))
        elif event.kind == "risk":
            p = event.payload
            self._twin.apply_risk(event.room_id, p["device_id"], p["level"], p["score"], event.t)
        elif event.kind == "candidate":
            from app.services.analytics.digital_twin.models import Candidate

            p = event.payload
            self._twin.assign_candidate(
                event.room_id, p["device_id"], Candidate.model_validate(p["candidate"]), event.t
            )
        elif event.kind == "telemetry":
            p = event.payload
            room = self._twin._room(event.room_id)
            dev = self._twin._device(room, p["device_id"])
            healthy = p.get("device_status") == "ok" and p.get("app_status") in ("ok", "unstable_internet")
            dev.status = "online" if healthy else "offline" if p.get("device_status") == "offline" else "online"
            if p.get("mobile_battery_level") is not None:
                dev.battery_pct = float(p["mobile_battery_level"])
            dev.last_seen = event.t
            room.updated_at = event.t

    # ── Read side ──

    def states(self) -> dict:
        return {room_id: self._twin.state(room_id) for room_id in self._twin.rooms()}

    def state(self, room_id: str) -> dict | None:
        return self._twin.state(room_id)
