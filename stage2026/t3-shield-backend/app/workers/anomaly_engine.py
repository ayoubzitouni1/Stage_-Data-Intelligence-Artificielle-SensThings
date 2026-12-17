"""Anomaly detection + behavioural analytics worker.

Periodically: pull new telemetry (heartbeats) since the durable cursor and
feed it through the AnalyticsPipeline — rules (+ optional ML detectors),
behavioural profiles, risk scoring, explanations. Detected anomalies are
persisted to Mongo and published on devices:{client_id} (type
"device.anomaly", explanation attached in details); risk snapshots and
profiles are upserted so the Dashboard API can serve them.

With ANALYTICS_ENABLED=false the worker degrades to the V1 rules-only flow
(same pipeline object, analytics side-effects skipped where possible).

Hardening follows the notification worker's playbook:
  - bounded batches (ANOMALY_BATCH_SIZE), ascending created_at
  - durable cursor in WorkerState (never replays history on first run)
  - cursor advances per batch, so a crash never reprocesses finished work
"""

import logging
from datetime import datetime, timezone

from app.config import settings
from app.models.worker_state import WorkerState
from app.services.analytics.pipeline import AnalyticsPipeline
from app.services.analytics.profile import BehaviorProfile
from app.services.anomaly.events import AnomalyEvent
from app.services.anomaly_bridge import (
    MongoAnalyticsStore,
    MongoAnomalyRepository,
    MongoTelemetrySource,
)
from app.services.pubsub import publish_anomaly

logger = logging.getLogger(__name__)

CURSOR_NAME = "anomaly_engine"

# Module singletons — pipeline state (windows, profiles, risk, cooldowns)
# must survive across runs.
_pipeline: AnalyticsPipeline | None = None
_source: MongoTelemetrySource | None = None
_repository: MongoAnomalyRepository | None = None
_analytics_store: MongoAnalyticsStore | None = None
_profiles_restored = False


def _load_ml_models() -> list:
    if not settings.ANOMALY_ML_MODELS_DIR:
        return []
    try:
        from app.services.analytics.ml import load_models

        return load_models(settings.ANOMALY_ML_MODELS_DIR)
    except Exception:
        logger.exception("ML model loading failed — running rules-only")
        return []


def _register_lstm(pipeline: AnalyticsPipeline) -> None:
    """V3: register ML_LSTM_TEMPORAL_ANOMALY via the engine's designed rule
    hook. Flag-gated (LSTM_ENABLED defaults False) and failure-isolated, so
    the V2 flow is untouched unless explicitly enabled."""
    if not (settings.LSTM_ENABLED and settings.LSTM_MODEL_DIR):
        return
    try:
        from app.services.analytics.ml.lstm import LSTMTemporalDetector, load_predictor

        predictor = load_predictor(settings.LSTM_MODEL_DIR)
        pipeline.engine.register_rule(LSTMTemporalDetector(predictor, pipeline.extractor))
        logger.info("LSTM temporal detector registered from %s", settings.LSTM_MODEL_DIR)
    except Exception:
        logger.exception("LSTM detector loading failed — continuing without it")


def _get_components() -> tuple[AnalyticsPipeline, MongoTelemetrySource, MongoAnomalyRepository, MongoAnalyticsStore]:
    global _pipeline, _source, _repository, _analytics_store
    if _pipeline is None:
        _pipeline = AnalyticsPipeline(
            ml_models=_load_ml_models(),
            dataset_enabled=False,  # dataset building is an offline/demo concern
        )
        _register_lstm(_pipeline)
        _source = MongoTelemetrySource()
        _repository = MongoAnomalyRepository()
        _analytics_store = MongoAnalyticsStore()
        logger.info(
            "Analytics pipeline initialized: %d rules, %d ML models, analytics=%s",
            len(_pipeline.engine.rules), len(_pipeline.ml_models), settings.ANALYTICS_ENABLED,
        )
    return _pipeline, _source, _repository, _analytics_store


async def _restore_profiles(pipeline: AnalyticsPipeline, store: MongoAnalyticsStore) -> None:
    """Warm-start behavioural profiles from Mongo (once per process)."""
    global _profiles_restored
    if _profiles_restored:
        return
    _profiles_restored = True
    try:
        for body in await store.load_profiles():
            pipeline.profiles.put(BehaviorProfile.from_dict(body))
        logger.info("Restored %d behaviour profiles", len(pipeline.profiles.all()))
    except Exception:
        logger.exception("Profile warm-start failed (starting cold)")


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


async def _persist_and_publish(
    repository: MongoAnomalyRepository,
    anomalies: list[AnomalyEvent],
    explanations: dict[str, str],
) -> None:
    if not anomalies:
        return
    await repository.save(anomalies)
    for a in anomalies:
        try:
            details = dict(a.details)
            if a.id in explanations:
                details["explanation"] = explanations[a.id]
            await publish_anomaly(
                client_id=a.client_id,
                device_id=a.device_id,
                org_unit_id=a.org_unit_id,
                anomaly_id=a.id,
                rule_id=a.rule_id,
                category=a.category,
                severity=a.severity.value,
                title=a.title,
                message=a.message,
                detected_at=a.detected_at.isoformat(),
                details=details,
            )
        except Exception:
            logger.exception("publish_anomaly failed (non-fatal) for %s", a.id)


async def run_anomaly_engine() -> None:
    if not settings.ANOMALY_ENGINE_ENABLED:
        return

    pipeline, source, repository, analytics_store = _get_components()
    if settings.ANALYTICS_ENABLED:
        await _restore_profiles(pipeline, analytics_store)

    # Naive UTC — the platform stores naive datetimes in Mongo.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cursor = await _load_cursor(now)
    batch_size = settings.ANOMALY_BATCH_SIZE

    pipeline.set_zones(await source.load_zones())

    total_events = 0
    all_anomalies: list[AnomalyEvent] = []
    explanations: dict[str, str] = {}      # anomaly_id → summary text
    touched: dict[str, tuple[str, str | None]] = {}  # device_id → (client_id, org_unit_id)

    while True:
        events = await source.fetch_events(since=cursor, until=now, limit=batch_size)
        if not events:
            break

        for event in events:
            touched[event.device_id] = (event.client_id, event.org_unit_id)
            if settings.ANALYTICS_ENABLED:
                res = pipeline.process_event(event)
                all_anomalies.extend(res.anomalies)
                for ex in res.explanations:
                    explanations[ex.anomaly_id] = ex.summary
            else:
                all_anomalies.extend(pipeline.engine.process_event(event))
        total_events += len(events)

        if len(events) < batch_size:
            break
        cursor = source.last_created_at or now
        await _save_cursor(cursor)

    await _save_cursor(now)

    # Absence-based rules (offline, immobility) across all tracked devices.
    if settings.ANALYTICS_ENABLED:
        sweep = pipeline.sweep(now)
        all_anomalies.extend(sweep.anomalies)
        for ex in sweep.explanations:
            explanations[ex.anomaly_id] = ex.summary
        for a in sweep.anomalies:
            touched.setdefault(a.device_id, (a.client_id, a.org_unit_id))
    else:
        all_anomalies.extend(pipeline.engine.sweep(now))

    await _persist_and_publish(repository, all_anomalies, explanations)

    # Upsert risk snapshots + profiles for devices touched this run.
    if settings.ANALYTICS_ENABLED:
        for device_id, (client_id, org_unit_id) in touched.items():
            try:
                breakdown = pipeline.risk.last(device_id) or pipeline.risk.compute(device_id, now)
                await analytics_store.save_risk(breakdown, client_id=client_id, org_unit_id=org_unit_id)
                profile = pipeline.profiles.get(device_id)
                if profile is not None:
                    await analytics_store.save_profile(profile, client_id=client_id)
            except Exception:
                logger.exception("Analytics persistence failed for device %s (non-fatal)", device_id)

    if total_events or all_anomalies:
        logger.info(
            "Anomaly engine: %d events processed, %d anomalies detected, %d devices scored",
            total_events, len(all_anomalies), len(touched),
        )
