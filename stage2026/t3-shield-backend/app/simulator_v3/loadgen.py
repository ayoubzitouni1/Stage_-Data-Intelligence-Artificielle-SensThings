"""V3 load generator — drive the whole intelligence stack in memory.

Simulates N devices (100 / 1000 / 10000) across rooms with realistic
behaviours and scripted incidents, then pushes everything through the REAL
production components (anomaly pipeline, localization engine, correlation,
twin, heatmaps) with no Mongo/Redis — measuring throughput and detection
outcomes. This is the capacity-planning and soak-testing harness.

Scripted mischief (fractions of the fleet):
  - offline_frac:  devices go silent mid-run (DEVICE_OFFLINE + sequences)
  - intruder_frac: devices wander into a forbidden zone (zone anomalies)
  - collab_group:  K devices share one movement schedule (collaborative fraud)
  - rf_loss:       radio blackouts (dead-reckoning stress)

Usage:
  python -m app.simulator_v3.loadgen --devices 100  --duration 120
  python -m app.simulator_v3.loadgen --devices 1000 --duration 60 --hz 0.2
  python -m app.simulator_v3.loadgen --devices 10000 --duration 30 --hz 0.1 --no-localization
"""

import argparse
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.services.analytics.correlation import CorrelationEngine
from app.services.analytics.digital_twin import DigitalTwin
from app.services.analytics.heatmap.builder import HeatmapBuilder
from app.services.analytics.pipeline import AnalyticsPipeline
from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef
from app.services.localization import (
    DefaultLocalizationEngine,
    LocalizationConfig,
    RoomSimulator,
)
from app.services.localization.simulator import default_anchors

START = datetime(2026, 1, 15, 9, 0, 0)


@dataclass
class LoadReport:
    devices: int = 0
    rooms: int = 0
    events: int = 0
    frames: int = 0
    estimates: int = 0
    anomalies: int = 0
    incidents: int = 0
    elapsed_s: float = 0.0
    events_per_s: float = 0.0
    anomaly_rules: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {**self.__dict__}


def run_load(
    devices: int = 100,
    duration_s: float = 120.0,
    hz: float = 0.5,
    rooms: int | None = None,
    offline_frac: float = 0.05,
    intruder_frac: float = 0.05,
    collab_group: int = 3,
    rf_loss_frac: float = 0.05,
    localization: bool = True,
    seed: int = 42,
) -> LoadReport:
    rooms = rooms or max(1, devices // 30)  # ~30 devices per exam room
    cfg = LocalizationConfig()
    zones = [
        ZoneDef(
            name="zone autorisée", kind="authorized",
            polygon=[(0, 0), (cfg.room_width_m, 0), (cfg.room_width_m, cfg.room_height_m), (0, cfg.room_height_m)],
        ),
        # Forbidden corner — wanderers/intruders will eventually enter it.
        ZoneDef(name="zone interdite", kind="forbidden",
                polygon=[(cfg.room_width_m - 4, cfg.room_height_m - 4),
                         (cfg.room_width_m, cfg.room_height_m - 4),
                         (cfg.room_width_m, cfg.room_height_m),
                         (cfg.room_width_m - 4, cfg.room_height_m)]),
    ]

    pipeline = AnalyticsPipeline(zones=zones, dataset_enabled=False)
    correlation = CorrelationEngine()
    twin = DigitalTwin(record=False)
    heatmap = HeatmapBuilder()
    loc_engine = DefaultLocalizationEngine(
        anchors=default_anchors(cfg.room_width_m, cfg.room_height_m), config=cfg
    ) if localization else None

    n_offline = int(devices * offline_frac)
    n_intruder = int(devices * intruder_frac)

    # ── Generate per-device traces (ground truth reused as future firmware
    #    positions: TelemetryEvent.position is the V3 data contract). ──
    all_events: list[TelemetryEvent] = []
    all_frames: dict[str, list] = {}
    for i in range(devices):
        device_id = f"dev-{i:05d}"
        room_id = f"room-{i % rooms:04d}"
        # Collaborators share one seed → synchronized movement/anomalies.
        dev_seed = seed if i < collab_group else seed + i
        profile = "wanderer" if i < n_intruder + collab_group else (
            "invigilator" if i % 7 == 0 else "static"
        )
        sim = RoomSimulator(config=cfg, seed=dev_seed, hz=hz)
        blackouts = [(duration_s * 0.4, duration_s * 0.55)] if (i % max(2, int(1 / max(rf_loss_frac, 1e-6)))) == 0 else []
        frames, truth = sim.generate(
            device_id, duration_s=duration_s, profile=profile, start=START,
            blackouts=blackouts, client_id="load-client", org_unit_id=room_id,
        )
        if localization:
            all_frames[device_id] = frames
        stop_at = duration_s * 0.6 if i < n_offline else None  # goes offline at 60%
        for t, x, y in truth:
            rel = (t - START).total_seconds()
            if stop_at is not None and rel > stop_at:
                break
            all_events.append(TelemetryEvent(
                device_id=device_id, client_id="load-client", org_unit_id=room_id,
                timestamp=t, position=Position(x=x, y=y),
                mobile=profile != "static", mobile_battery_level=90 - int(rel / 60),
            ))

    all_events.sort(key=lambda e: e.timestamp)

    # ── Drive the stack ──
    t0 = time.perf_counter()
    report = LoadReport(devices=devices, rooms=rooms, events=len(all_events))
    anomalies = []
    for event in all_events:
        res = pipeline.process_event(event)
        anomalies.extend(res.anomalies)
        twin.apply_telemetry(event)
        if event.org_unit_id and event.position:
            heatmap.add_position(event.org_unit_id, event.position, event.timestamp)
        for a in res.anomalies:
            twin.apply_anomaly(a)

    # Localization pass (frame streams per device).
    if loc_engine is not None:
        for device_id, frames in all_frames.items():
            for f in frames:
                est = loc_engine.process(f)
                if est is not None:
                    report.estimates += 1
            report.frames += len(frames)

    # Offline sweep at end-of-run + correlation over everything.
    sweep = pipeline.sweep(START + timedelta(seconds=duration_s + 400))
    anomalies.extend(sweep.anomalies)
    incidents = correlation.feed(anomalies, START + timedelta(seconds=duration_s + 400))

    report.elapsed_s = round(time.perf_counter() - t0, 3)
    report.anomalies = len(anomalies)
    report.incidents = len(incidents)
    report.events_per_s = round(len(all_events) / report.elapsed_s, 1) if report.elapsed_s else 0.0
    for a in anomalies:
        report.anomaly_rules[a.rule_id] = report.anomaly_rules.get(a.rule_id, 0) + 1
    return report


def main() -> None:
    p = argparse.ArgumentParser(description="Générateur de charge V3 (sans Mongo/Redis)")
    p.add_argument("--devices", type=int, default=100)
    p.add_argument("--duration", type=float, default=120.0, help="durée simulée en secondes")
    p.add_argument("--hz", type=float, default=0.5, help="cadence télémétrie par device")
    p.add_argument("--rooms", type=int, default=None)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-localization", action="store_true")
    args = p.parse_args()

    print(f"Charge: {args.devices} devices × {args.duration}s @ {args.hz} Hz …")
    r = run_load(
        devices=args.devices, duration_s=args.duration, hz=args.hz,
        rooms=args.rooms, localization=not args.no_localization, seed=args.seed,
    )
    print(f"  événements traités : {r.events} en {r.elapsed_s}s ({r.events_per_s}/s)")
    print(f"  estimations position: {r.estimates}/{r.frames} frames")
    print(f"  anomalies           : {r.anomalies} {r.anomaly_rules}")
    print(f"  incidents corrélés  : {r.incidents}")


if __name__ == "__main__":
    main()
