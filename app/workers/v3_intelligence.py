"""V3 intelligence worker — localization, correlation, twin, heatmaps, drift.

A SEPARATE job from the V1/V2 anomaly engine worker: it never mutates V2
state or collections, has its own durable cursor, and every capability is
individually flag-gated (all OFF by default). Flow per run:

    heartbeats since cursor ──► TelemetryEvent
        ├─ [LOCALIZATION_ENABLED] SimulatedFrameSource → LocalizationEngine
        │      → PositionFix upserts + device.position + trajectory stats
        ├─ [DIGITAL_TWIN_ENABLED] twin.apply_telemetry / apply_position
        ├─ [HEATMAP_ENABLED]      movement accumulation
        └─ [MLOPS_ENABLED]        feature rows → drift monitor → report file
    anomalies since cursor ──► [CORRELATION_ENABLED] CorrelationEngine
        → correlated_incidents + device.incident.correlated + twin incidents
    every TWIN_SNAPSHOT_INTERVAL: twin snapshots + device.digital_twin

Every side effect is individually try/except-guarded: a broken V3 feature
must never take the worker process (which also runs V1/V2 jobs) down.
"""

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models.worker_state import WorkerState
from app.services.analytics.correlation import CorrelationEngine
from app.services.analytics.digital_twin import DigitalTwin
from app.services.analytics.heatmap import HeatmapBuilder
from app.services.analytics.heatmap.summary import scope_summary
from app.services.analytics.mlops import FeatureDriftMonitor
from app.services.anomaly.config import AnomalyEngineConfig
from app.services.anomaly.state import DeviceStateStore
from app.services.analytics.features import FeatureExtractor
from app.services.anomaly_bridge import MongoTelemetrySource
from app.services.localization import (
    DefaultLocalizationEngine,
    LocalizationConfig,
    Trajectory,
    TrajectoryAnalyzer,
)
from app.services.localization.simulator import default_anchors
from app.services.localization_bridge import MongoV3Store, SimulatedFrameSource
from app.services import pubsub_v3

logger = logging.getLogger(__name__)

CURSOR_NAME = "v3_intelligence"

# Module singletons — engines keep per-device state across runs.
_components: dict | None = None


def _v3_enabled() -> bool:
    return any((
        settings.LOCALIZATION_ENABLED,
        settings.CORRELATION_ENABLED,
        settings.DIGITAL_TWIN_ENABLED,
        settings.HEATMAP_ENABLED,
        settings.MLOPS_ENABLED,
    ))


def _get_components() -> dict:
    global _components
    if _components is None:
        loc_config = LocalizationConfig(
            room_width_m=settings.LOCALIZATION_ROOM_WIDTH_M,
            room_height_m=settings.LOCALIZATION_ROOM_HEIGHT_M,
            kalman_enabled=settings.KALMAN_ENABLED,
        )
        _components = {
            "loc_config": loc_config,
            "loc_engine": DefaultLocalizationEngine(
                anchors=default_anchors(loc_config.room_width_m, loc_config.room_height_m),
                config=loc_config,
            ),
            "frame_source": SimulatedFrameSource(loc_config),
            "correlation": CorrelationEngine(),
            "twin": DigitalTwin(record=False),  # journal rebuilt from Mongo at replay time
            "heatmap": HeatmapBuilder(),
            "drift": FeatureDriftMonitor(),
            "extractor": FeatureExtractor(),
            "state_store": DeviceStateStore(AnomalyEngineConfig()),
            "trajectories": {},          # device_id → Trajectory
            "analyzer": TrajectoryAnalyzer(),
            "store": MongoV3Store(),
            "source": MongoTelemetrySource(),
            "last_snapshot_at": None,    # datetime of last twin snapshot round
            "drift_reference_set": False,
            "feature_rows": [],          # rows accumulated toward drift windows
        }
        logger.info(
            "V3 intelligence initialized (localization=%s kalman=%s correlation=%s twin=%s heatmap=%s mlops=%s)",
            settings.LOCALIZATION_ENABLED, settings.KALMAN_ENABLED, settings.CORRELATION_ENABLED,
            settings.DIGITAL_TWIN_ENABLED, settings.HEATMAP_ENABLED, settings.MLOPS_ENABLED,
        )
    return _components


async def _load_cursor(now: datetime) -> datetime:
    state = await WorkerState.get(CURSOR_NAME)
    if state:
        return state.last_ts
    await WorkerState(id=CURSOR_NAME, last_ts=now).insert()
    return now


async def _save_cursor(ts: datetime) -> None:
    state = await WorkerState.get(CURSOR_NAME)
    if state:
        state.last_ts = ts
        state.updated_at = datetime.now(timezone.utc)
        await state.save()
    else:
        await WorkerState(id=CURSOR_NAME, last_ts=ts).insert()


# ── Per-capability steps (each failure-isolated) ─────────────────────────────


async def _step_localization(c: dict, events) -> None:
    estimates = []
    for event in events:
        frame = c["frame_source"].frame_for(event)
        est = c["loc_engine"].process(frame)
        if est is None:
            continue
        estimates.append((est, event.client_id, event.org_unit_id))
        traj = c["trajectories"].setdefault(est.device_id, Trajectory(device_id=est.device_id))
        traj.add(est)
        if settings.DIGITAL_TWIN_ENABLED:
            c["twin"].apply_position(event.org_unit_id or "unassigned", est)
        if settings.HEATMAP_ENABLED and event.org_unit_id:
            c["heatmap"].add_position(event.org_unit_id, est.position, est.timestamp)

    if not estimates:
        return
    await c["store"].save_estimates(estimates)

    # Publish only the latest estimate per device (the WS is a live view, not
    # a history stream) + refreshed trajectory stats.
    latest: dict[str, tuple] = {}
    for est, client_id, org_unit_id in estimates:
        latest[est.device_id] = (est, client_id, org_unit_id)
    for est, client_id, org_unit_id in latest.values():
        try:
            await pubsub_v3.publish_position(
                client_id, est.device_id, org_unit_id,
                x=est.position.x, y=est.position.y,
                confidence=est.confidence, error_m=est.error_m,
                speed_mps=est.speed_mps, heading_deg=est.heading_deg,
                method=est.method, timestamp=est.timestamp.isoformat(),
            )
            stats = c["analyzer"].analyze(c["trajectories"][est.device_id])
            await pubsub_v3.publish_trajectory(client_id, est.device_id, org_unit_id, stats=stats.as_dict())
        except Exception:
            logger.exception("V3 position publish failed (non-fatal) for %s", est.device_id)


async def _step_correlation(c: dict, since: datetime, now: datetime) -> datetime | None:
    anomalies, last_created = await c["store"].load_anomalies_since(since)
    if not anomalies:
        return None
    incidents = c["correlation"].feed(anomalies, now)

    if settings.HEATMAP_ENABLED:
        for a in anomalies:
            if a.org_unit_id:
                try:
                    c["heatmap"].add_anomaly(a.org_unit_id, None, a.detected_at, a.severity)
                except Exception:
                    logger.exception("V3 heatmap anomaly accumulation failed (non-fatal)")
    if settings.DIGITAL_TWIN_ENABLED:
        for a in anomalies:
            try:
                c["twin"].apply_anomaly(a)
            except Exception:
                logger.exception("V3 twin anomaly apply failed (non-fatal)")

    if incidents:
        await c["store"].save_incidents(incidents)
        for i in incidents:
            try:
                await pubsub_v3.publish_correlated_incident(
                    i.client_id or "", i.org_unit_id,
                    incident_id=i.id, kind=str(i.kind), pattern_id=i.pattern_id,
                    device_ids=i.device_ids, score=i.score, severity=i.severity.value,
                    title=i.title, message=i.message, detected_at=i.detected_at.isoformat(),
                )
            except Exception:
                logger.exception("V3 incident publish failed (non-fatal) for %s", i.id)
        logger.info("V3 correlation: %d incidents from %d anomalies", len(incidents), len(anomalies))
    return last_created


async def _step_twin_snapshots(c: dict, events, now: datetime) -> None:
    last = c["last_snapshot_at"]
    if last is not None and (now - last).total_seconds() < settings.TWIN_SNAPSHOT_INTERVAL_SECONDS:
        return
    c["last_snapshot_at"] = now
    client_by_room: dict[str, str] = {}
    for e in events:
        if e.org_unit_id:
            client_by_room[e.org_unit_id] = e.client_id
    for room_id in c["twin"].rooms():
        snap = c["twin"].snapshot(room_id)
        if snap is None:
            continue
        client_id = client_by_room.get(room_id, "")
        try:
            await c["store"].save_twin_snapshot(snap, client_id=client_id)
            await pubsub_v3.publish_twin(
                client_id, room_id, seq=snap.seq, taken_at=snap.taken_at.isoformat(),
                n_devices=len(snap.state.get("devices", {})),
                n_incidents=len(snap.state.get("incidents", [])),
            )
        except Exception:
            logger.exception("V3 twin snapshot failed (non-fatal) for room %s", room_id)


async def _step_heatmap_publish(c: dict, events) -> None:
    """Publish a summary refresh hint per touched room (bounded, best-effort)."""
    touched: dict[str, str] = {}
    for e in events:
        if e.org_unit_id:
            touched[e.org_unit_id] = e.client_id
    for room_id, client_id in list(touched.items())[:20]:
        try:
            summary = scope_summary(c["heatmap"], "movement", room_id)
            await pubsub_v3.publish_heatmap(client_id, room_id, kind="movement", summary=summary)
        except Exception:
            logger.exception("V3 heatmap publish failed (non-fatal) for %s", room_id)


def _step_drift(c: dict, events) -> None:
    """Accumulate feature rows; once windows fill, write a drift report file
    the dashboard API can serve (worker and API are separate processes)."""
    extractor, store = c["extractor"], c["state_store"]
    for event in events:
        state = store.get_or_create(event.device_id)
        metrics = state.add_event(event, AnomalyEngineConfig())
        c["feature_rows"].append(extractor.extract(state, event, metrics).as_list())

    rows = c["feature_rows"]
    monitor: FeatureDriftMonitor = c["drift"]
    if not c["drift_reference_set"]:
        if len(rows) >= 200:
            monitor.set_reference(rows[:200])
            c["drift_reference_set"] = True
            del rows[:200]
        return
    if len(rows) < 100:
        return
    monitor.observe(rows[:100])
    del rows[:100]
    report = monitor.report()
    try:
        os.makedirs(os.path.join(settings.MLOPS_ROOT, "drift"), exist_ok=True)
        path = os.path.join(settings.MLOPS_ROOT, "drift", "latest.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"generated_at": datetime.now(timezone.utc).isoformat(), **report.as_dict()}, f)
    except OSError:
        logger.warning("V3 drift report not persisted (MLOPS_ROOT=%s unwritable)", settings.MLOPS_ROOT)


# ── Entry point ──────────────────────────────────────────────────────────────


async def run_v3_intelligence() -> None:
    if not _v3_enabled():
        return

    c = _get_components()
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC, platform convention
    cursor = await _load_cursor(now)

    events = await c["source"].fetch_events(since=cursor, until=now, limit=settings.V3_BATCH_SIZE)

    if settings.DIGITAL_TWIN_ENABLED:
        for event in events:
            try:
                c["twin"].apply_telemetry(event)
            except Exception:
                logger.exception("V3 twin telemetry apply failed (non-fatal)")

    if settings.LOCALIZATION_ENABLED and events:
        try:
            await _step_localization(c, events)
        except Exception:
            logger.exception("V3 localization step failed (non-fatal)")

    if settings.CORRELATION_ENABLED:
        try:
            await _step_correlation(c, cursor - timedelta(seconds=60), now)
        except Exception:
            logger.exception("V3 correlation step failed (non-fatal)")

    if settings.MLOPS_ENABLED and events:
        try:
            _step_drift(c, events)
        except Exception:
            logger.exception("V3 drift step failed (non-fatal)")

    if settings.HEATMAP_ENABLED and events:
        try:
            await _step_heatmap_publish(c, events)
        except Exception:
            logger.exception("V3 heatmap step failed (non-fatal)")

    if settings.DIGITAL_TWIN_ENABLED:
        try:
            await _step_twin_snapshots(c, events, now)
        except Exception:
            logger.exception("V3 twin snapshot step failed (non-fatal)")

    await _save_cursor(now)

    if events:
        logger.info("V3 intelligence: %d events processed", len(events))
