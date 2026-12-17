"""Simulated IoT scenarios for the anomaly engine demo.

Each scenario builds a list of steps against a fresh simulated clock:
  ("event", TelemetryEvent) — fed to engine.process_event
  ("sweep", datetime)       — engine.sweep(now=..., device_ids=[device])

Timestamps are SIMULATED (spaced by minutes) but injected in real seconds,
so a 16-minute immobility plays back in a few seconds of wall-clock.

Design note: the "normal" patrol walks a rectangular loop (90° corners, below
the 100° sharp-turn threshold) — a straight out-and-back patrol would fire
SHARP_TURN on every half-turn, which is exactly the kind of false positive
threshold tuning must avoid. Targeted scenarios use straight-line walks so
each one triggers only its expected rules.
"""

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef

# ── Demo room: 30 m × 15 m ──────────────────────────────────────────────────

ROOM_W, ROOM_H = 30.0, 15.0

DEMO_ZONES = [
    ZoneDef(
        id="zone-auth",
        name="Salle d'examen (autorisée)",
        kind="authorized",
        polygon=[(1.0, 1.0), (24.0, 1.0), (24.0, 14.0), (1.0, 14.0)],
    ),
    ZoneDef(
        id="zone-forbidden",
        name="Salle des archives (interdite)",
        kind="forbidden",
        polygon=[(25.0, 9.0), (29.5, 9.0), (29.5, 14.5), (25.0, 14.5)],
    ),
]

# Rectangular patrol loop inside the authorized zone (90° corners only).
_LOOP = [(3.0, 3.0), (22.0, 3.0), (22.0, 12.0), (3.0, 12.0)]
_LOOP_LEN = 2 * ((22.0 - 3.0) + (12.0 - 3.0))  # 56 m


def _loop_point(u: float) -> tuple[float, float]:
    """Point at arclength u (meters) along the rectangular patrol loop."""
    u = u % _LOOP_LEN
    for i in range(4):
        ax, ay = _LOOP[i]
        bx, by = _LOOP[(i + 1) % 4]
        seg = abs(bx - ax) + abs(by - ay)
        if u <= seg:
            t = u / seg
            return ax + (bx - ax) * t, ay + (by - ay) * t
        u -= seg
    return _LOOP[0]


@dataclass
class Scenario:
    name: str
    label: str
    description: str
    expected: list[str]  # rule_ids this scenario should trigger ([] = clean)
    device_id: str
    steps: list = field(default_factory=list)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class _Sim:
    """One simulated device with an advancing simulated clock."""

    def __init__(self, device_id: str, x: float, y: float, battery: int = 90):
        self.device_id = device_id
        self.t = _now()
        self.x, self.y = x, y
        self.battery = battery
        self.loop_u = 0.0  # arclength along the patrol loop

    def event(
        self,
        *,
        dt_s: float = 30,
        dx: float = 0.0,
        dy: float = 0.0,
        battery: int | None = None,
        position: bool = True,
        **overrides,
    ) -> tuple:
        self.t += timedelta(seconds=dt_s)
        self.x += dx
        self.y += dy
        if battery is not None:
            self.battery = battery
        payload = dict(
            device_id=self.device_id,
            client_id="demo-client",
            timestamp=self.t,
            position=Position(x=round(self.x, 2), y=round(self.y, 2)) if position else None,
            device_status="ok",
            app_status="ok",
            sdr_status="ready",
            mobile_battery_level=self.battery,
            mobile=None,
            actif=True,
            device_resources={"temperature_c": 45.0, "cpu_load_1m": 1.2},
        )
        payload.update(overrides)
        return ("event", TelemetryEvent(**payload))

    def loop_step(self, *, advance_m: float, dt_s: float) -> tuple:
        """Advance along the rectangular patrol loop by advance_m meters."""
        self.loop_u += advance_m
        nx, ny = _loop_point(self.loop_u)
        return self.event(dt_s=dt_s, dx=nx - self.x, dy=ny - self.y)

    def sweep(self, offset_s: float = 1) -> tuple:
        return ("sweep", self.t + timedelta(seconds=offset_s))


def _loop_walk(sim: _Sim, n: int, speed: float = 1.0, dt_s: float = 10) -> list:
    """n patrol steps along the loop at ~speed m/s (with jitter)."""
    return [
        sim.loop_step(advance_m=speed * dt_s * random.uniform(0.92, 1.08), dt_s=dt_s)
        for _ in range(n)
    ]


def _straight_walk(sim: _Sim, n: int, dx: float = 1.0, dt_s: float = 30) -> list:
    """n straight small steps east — constant heading, no turn anomalies."""
    return [sim.event(dt_s=dt_s, dx=dx) for _ in range(n)]


# ── Scenario builders (fresh clock each call) ────────────────────────────────


def build_scenarios() -> list[Scenario]:
    random.seed(42)  # reproducible demo
    scenarios: list[Scenario] = []

    # 1 — Normal patrol: rectangular loop, ~0.9 m/s, short legs (4.5 m) so a
    #     leg crossing a 90° corner never reads as a >100° chord turn.
    s = _Sim("SIM-NORMAL", 3, 3)
    scenarios.append(Scenario(
        name="normal", label="Patrouille normale",
        description="Vérificateur qui patrouille en boucle à ~0,9 m/s — aucune anomalie attendue.",
        expected=[], device_id=s.device_id,
        steps=_loop_walk(s, 16, speed=0.9, dt_s=5),
    ))

    # 2 — Device offline: events then 400 s of silence, sweep after threshold
    s = _Sim("SIM-OFFLINE", 6, 6)
    steps = _straight_walk(s, 3)
    s.t += timedelta(seconds=400)  # silence > offline_threshold (360 s)
    steps.append(s.sweep())
    scenarios.append(Scenario(
        name="offline", label="Appareil hors ligne",
        description="Plus aucune télémétrie pendant 400 s (seuil 360 s).",
        expected=["DEVICE_OFFLINE"], device_id=s.device_id, steps=steps,
    ))

    # 3 — Signal loss: a 240 s gap then telemetry resumes
    s = _Sim("SIM-SIGNAL", 8, 8)
    steps = _straight_walk(s, 3)
    steps.append(s.event(dt_s=240, dx=1.0))  # gap > signal_gap (180 s)
    scenarios.append(Scenario(
        name="signal_loss", label="Perte de signal",
        description="Silence de 240 s entre deux télémétries (seuil 180 s), puis reprise.",
        expected=["SIGNAL_LOSS"], device_id=s.device_id, steps=steps,
    ))

    # 4 — Abnormal immobility: same position for 17 minutes
    s = _Sim("SIM-IMMOBILE", 10, 10)
    steps = [s.event(dt_s=60) for _ in range(17)]  # 17 min immobile (seuil 15 min)
    steps.append(s.sweep())
    scenarios.append(Scenario(
        name="immobility", label="Immobilité anormale",
        description="Appareil posé (aucun mouvement) pendant 17 min (seuil 15 min).",
        expected=["ABNORMAL_IMMOBILITY"], device_id=s.device_id, steps=steps,
    ))

    # 5 — Abnormal speed: 4 m/s dash, same heading, stays inside the zone
    s = _Sim("SIM-SPEED", 4, 4)
    steps = _straight_walk(s, 2, dx=4.0, dt_s=10)  # x: 4→8→12 (0.4 m/s)
    steps.append(s.event(dt_s=2.5, dx=10.0))       # 10 m in 2.5 s = 4 m/s → x=22
    scenarios.append(Scenario(
        name="speed", label="Vitesse anormale",
        description="Déplacement à 4 m/s — course (seuil 3 m/s).",
        expected=["ABNORMAL_SPEED"], device_id=s.device_id, steps=steps,
    ))

    # 6 — Position jump (teleport): ~15 m in 1 s, stays inside the zone
    s = _Sim("SIM-JUMP", 3, 3)
    steps = _straight_walk(s, 2, dx=2.0, dt_s=30)  # x: 3→5→7
    steps.append(s.event(dt_s=1, dx=13.0, dy=7.0))  # √(169+49)≈14.8 m in 1 s
    scenarios.append(Scenario(
        name="jump", label="Incohérence de position",
        description="Saut de ~15 m en 1 s — physiquement impossible (données corrompues).",
        expected=["POSITION_JUMP"], device_id=s.device_id, steps=steps,
    ))

    # 7 — Sharp turn: east at 0.7 m/s then a 180° reversal
    s = _Sim("SIM-TURN", 3, 7)
    steps = [
        s.event(dt_s=10, dx=7.0),   # east, 0.7 m/s
        s.event(dt_s=10, dx=7.0),   # east again (heading established) → x=17
        s.event(dt_s=10, dx=-7.0),  # reversal — 180° turn at 0.7 m/s
    ]
    scenarios.append(Scenario(
        name="sharp_turn", label="Changement brutal de trajectoire",
        description="Demi-tour à 180° en pleine marche (seuil 100°).",
        expected=["SHARP_TURN"], device_id=s.device_id, steps=steps,
    ))

    # 8 — Zone exit: slow walk out of the authorized polygon (y stays low,
    #     so the forbidden archives room is NOT entered)
    s = _Sim("SIM-EXIT", 20, 5)
    steps = [
        s.event(dt_s=30, dx=2.0),  # x=22, inside
        s.event(dt_s=30, dx=2.0),  # x=24, border
        s.event(dt_s=30, dx=3.0),  # x=27, y=5 → outside authorized
    ]
    scenarios.append(Scenario(
        name="zone_exit", label="Sortie de zone autorisée",
        description="L'appareil quitte le polygone autorisé de la salle d'examen.",
        expected=["ZONE_EXIT"], device_id=s.device_id, steps=steps,
    ))

    # 9 — Forbidden zone: walks into the archives room
    s = _Sim("SIM-FORBID", 22, 11)
    steps = [
        s.event(dt_s=30, dx=1.5),          # x=23.5, inside
        s.event(dt_s=30, dx=3.5, dy=1.0),  # x=27, y=12 → inside forbidden
    ]
    scenarios.append(Scenario(
        name="forbidden", label="Entrée en zone interdite",
        description="L'appareil entre dans la salle des archives (zone interdite) — CRITIQUE.",
        expected=["FORBIDDEN_ZONE", "ZONE_EXIT"], device_id=s.device_id, steps=steps,
    ))

    # 10 — Sensor fault: bad statuses + overheating
    s = _Sim("SIM-SENSOR", 7, 12)
    steps = _straight_walk(s, 2)
    steps.append(s.event(
        dt_s=30, dx=1.0,
        device_status="antenna disconnected",
        sdr_status="usb_errors",
        device_resources={"temperature_c": 88.0, "cpu_load_1m": 3.9},
    ))
    scenarios.append(Scenario(
        name="sensor_fault", label="Capteur défaillant",
        description="Antenne déconnectée, erreurs USB SDR, température 88 °C.",
        expected=["SENSOR_FAULT"], device_id=s.device_id, steps=steps,
    ))

    # 11 — Low battery
    s = _Sim("SIM-BATTERY", 12, 4, battery=20)
    steps = [s.event(dt_s=30, dx=1.0, battery=17), s.event(dt_s=30, dx=1.0, battery=12)]
    scenarios.append(Scenario(
        name="low_battery", label="Batterie faible",
        description="Batterie à 12 % (seuil 15 %) — l'appareil va s'éteindre en plein examen.",
        expected=["LOW_BATTERY"], device_id=s.device_id, steps=steps,
    ))

    # 12 — Data inconsistency: battery jumps +45 % between samples
    s = _Sim("SIM-INCONS", 14, 9, battery=45)
    steps = [s.event(dt_s=30, dx=1.0), s.event(dt_s=30, dx=1.0, battery=90)]
    scenarios.append(Scenario(
        name="inconsistency", label="Incohérence des données",
        description="Batterie qui passe de 45 % à 90 % sans chargeur — télémétrie corrompue.",
        expected=["DATA_INCONSISTENCY"], device_id=s.device_id, steps=steps,
    ))

    # 13 — Missing data: expected fields absent
    s = _Sim("SIM-MISSING", 16, 6)
    steps = _straight_walk(s, 2)
    steps.append(s.event(dt_s=30, position=False, mobile_battery_level=None))
    scenarios.append(Scenario(
        name="missing_data", label="Données manquantes",
        description="Télémétrie sans position ni niveau de batterie.",
        expected=["MISSING_DATA"], device_id=s.device_id, steps=steps,
    ))

    # 14 — Unusual behaviour: stable ~0.5 m/s corridor walk, then a 2.6 m/s
    #      burst — UNDER the absolute 3 m/s threshold, so only the per-device
    #      statistical baseline (z-score) catches it. Half-turns at corridor
    #      ends are taken SLOWLY (0.26 m/s < sharp_turn_min_speed 0.5), like a
    #      real verificator slowing down to turn around — no SHARP_TURN noise.
    s = _Sim("SIM-BEHAVIOR", 3.0, 9.0)
    steps = []
    direction = 1
    for i in range(26):  # 25+ speed samples ≥ baseline_min (20)
        room_ahead = (22.0 - s.x) if direction > 0 else (s.x - 3.0)
        if room_ahead < 4.75:
            direction *= -1  # slow reversal leg: 4.75 m in 18 s = 0.26 m/s
            steps.append(s.event(dt_s=18, dx=4.75 * direction))
        else:  # normal leg: 4.75 m in ~9.5 s ≈ 0.5 m/s (dt jitter → std > 0)
            steps.append(s.event(dt_s=9.5 * random.uniform(0.95, 1.05), dx=4.75 * direction))
    # Burst in the CURRENT direction (no turn), sized to stay in the room.
    if (22.0 - s.x if direction > 0 else s.x - 3.0) < 9.5:
        direction *= -1
        steps.append(s.event(dt_s=18, dx=4.75 * direction))  # slow turn first
    steps.append(s.event(dt_s=3.5, dx=9.0 * direction))  # 9 m in 3.5 s ≈ 2.6 m/s
    scenarios.append(Scenario(
        name="behavior", label="Comportement inhabituel",
        description="Vitesse 2,6 m/s — sous le seuil absolu (3 m/s) mais très au-dessus de la baseline de CET appareil (z-score > 3).",
        expected=["UNUSUAL_BEHAVIOR"], device_id=s.device_id, steps=steps,
    ))

    return scenarios
