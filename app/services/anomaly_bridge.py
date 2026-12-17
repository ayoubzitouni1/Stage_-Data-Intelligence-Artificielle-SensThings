"""MongoDB implementations of the anomaly engine's storage protocols.

This module is the ONLY place where the anomaly engine touches Beanie/Mongo.
It implements the same protocols as the in-memory versions in
services/anomaly/repository.py, so swapping mock ↔ real DB is transparent:

    # without DB (demo, tests):
    repo, source = InMemoryAnomalyRepository(), InMemoryTelemetrySource(...)
    # with DB (worker, production):
    repo, source = MongoAnomalyRepository(), MongoTelemetrySource()

Telemetry today = DeviceHeartbeat documents mapped to TelemetryEvent. When
richer collections appear (continuous positions, RSSI), extend fetch_events
to merge them — the engine core will not change.
"""

import logging
from datetime import datetime, timezone

from app.models.anomaly import Anomaly
from app.models.behavior_profile import BehaviorProfileDoc
from app.models.device import Device
from app.models.device_heartbeat import DeviceHeartbeat
from app.models.device_risk import DeviceRisk
from app.models.zone import Zone
from app.services.anomaly.events import AnomalyEvent, Severity, TelemetryEvent, ZoneDef

logger = logging.getLogger(__name__)


# ── Mappers ──────────────────────────────────────────────────────────────────


def heartbeat_to_event(hb: DeviceHeartbeat, org_unit_id: str | None = None) -> TelemetryEvent:
    """Map a stored heartbeat to the engine's input format.

    position stays None — today's firmware doesn't send in-room coordinates.
    The movement rules degrade gracefully (immobility falls back to the
    `mobile` flag; speed/zone rules stay dormant until position arrives).
    """
    return TelemetryEvent(
        device_id=hb.device_id,
        client_id=hb.client_id,
        verificator_id=hb.verificator_id,
        org_unit_id=org_unit_id,
        timestamp=hb.timestamp,
        device_status=hb.device_status,
        app_status=hb.app_status,
        sdr_status=hb.sdr_status,
        mobile_battery_level=hb.mobile_battery_level,
        mobile=hb.mobile,
        actif=hb.actif,
        device_resources=hb.device_resources,
    )


def anomaly_to_document(a: AnomalyEvent) -> Anomaly:
    return Anomaly(
        id=a.id,
        client_id=a.client_id,
        device_id=a.device_id,
        org_unit_id=a.org_unit_id,
        rule_id=a.rule_id,
        category=a.category,
        severity=a.severity.value,
        title=a.title,
        message=a.message,
        detected_at=a.detected_at,
        event_timestamp=a.event_timestamp,
        details=a.details,
        status=a.status,
    )


def document_to_anomaly(doc: Anomaly) -> AnomalyEvent:
    return AnomalyEvent(
        id=doc.id,
        client_id=doc.client_id,
        device_id=doc.device_id,
        org_unit_id=doc.org_unit_id,
        rule_id=doc.rule_id,
        category=doc.category,
        severity=Severity(doc.severity),
        title=doc.title,
        message=doc.message,
        detected_at=doc.detected_at,
        event_timestamp=doc.event_timestamp,
        details=doc.details,
        status=doc.status,
    )


# ── Mongo implementations of the protocols ───────────────────────────────────


class MongoAnomalyRepository:
    """AnomalyRepository backed by the `anomalies` collection."""

    async def save(self, anomalies) -> None:
        if not anomalies:
            return
        await Anomaly.insert_many([anomaly_to_document(a) for a in anomalies])

    async def list(
        self,
        *,
        client_id: str | None = None,
        device_id: str | None = None,
        severity: Severity | None = None,
        status: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AnomalyEvent]:
        query: dict = {}
        if client_id is not None:
            query["client_id"] = client_id
        if device_id is not None:
            query["device_id"] = device_id
        if severity is not None:
            query["severity"] = severity.value
        if status is not None:
            query["status"] = status
        if since is not None or until is not None:
            rng: dict = {}
            if since is not None:
                rng["$gte"] = since
            if until is not None:
                rng["$lte"] = until
            query["detected_at"] = rng
        docs = (
            await Anomaly.find(query)
            .sort("-detected_at")
            .skip(offset)
            .limit(limit)
            .to_list()
        )
        return [document_to_anomaly(d) for d in docs]

    async def update_status(self, anomaly_id: str, status: str) -> bool:
        doc = await Anomaly.get(anomaly_id)
        if not doc:
            return False
        doc.status = status
        doc.updated_at = datetime.utcnow()
        await doc.save()
        return True


class MongoTelemetrySource:
    """TelemetrySource backed by device_heartbeats (+ zones collection).

    Cursor field = created_at (server-side arrival time), NOT timestamp
    (device clock): a device with a drifting clock must not make the worker
    skip or replay data — same reasoning as the notification worker's
    received_at cursor.
    """

    def __init__(self) -> None:
        self._org_unit_cache: dict[str, str | None] = {}
        # created_at of the last heartbeat returned by fetch_events — the
        # worker uses it as its durable cursor between full batches.
        self.last_created_at: datetime | None = None

    async def fetch_events(
        self, since: datetime, until: datetime, limit: int = 500
    ) -> list[TelemetryEvent]:
        heartbeats = (
            await DeviceHeartbeat.find(
                DeviceHeartbeat.created_at > since,
                DeviceHeartbeat.created_at <= until,
            )
            .sort("+created_at")
            .limit(limit)
            .to_list()
        )
        if not heartbeats:
            return []
        self.last_created_at = heartbeats[-1].created_at

        # Enrich org_unit_id from the device (cached — devices rarely move).
        missing = {hb.device_id for hb in heartbeats} - self._org_unit_cache.keys()
        if missing:
            devices = await Device.find({"_id": {"$in": list(missing)}}).to_list()
            for d in devices:
                self._org_unit_cache[d.id] = d.org_unit_id
            for dev_id in missing - {d.id for d in devices}:
                self._org_unit_cache[dev_id] = None

        return [heartbeat_to_event(hb, self._org_unit_cache.get(hb.device_id)) for hb in heartbeats]

    async def load_zones(self) -> list[ZoneDef]:
        docs = await Zone.find(Zone.is_active == True).to_list()  # noqa: E712
        zones: list[ZoneDef] = []
        for z in docs:
            try:
                zones.append(ZoneDef(
                    id=z.id,
                    name=z.name,
                    kind=z.kind,
                    polygon=[(p[0], p[1]) for p in z.polygon],
                    org_unit_id=z.org_unit_id,
                    classroom=z.classroom,
                ))
            except Exception:
                logger.exception("Invalid zone %s skipped", z.id)
        return zones


# ── Analytics persistence (V2: profiles + risk snapshots) ────────────────────


class MongoAnalyticsStore:
    """Upserts behavioural profiles and risk snapshots so the Dashboard API
    (a separate process) can serve them — the worker's in-memory pipeline
    state is not reachable from the API pods."""

    async def save_profile(self, profile, client_id: str = "") -> None:
        """profile: services/analytics/profile.BehaviorProfile"""
        body = profile.as_dict()
        doc = await BehaviorProfileDoc.get(profile.device_id)
        if doc is None:
            doc = BehaviorProfileDoc(id=profile.device_id, client_id=client_id)
        doc.client_id = client_id or doc.client_id
        doc.n_events = body["n_events"]
        doc.first_seen = body["first_seen"]
        doc.last_seen = body["last_seen"]
        doc.stats = body["stats"]
        doc.updated_at = datetime.now(timezone.utc)
        await doc.save()

    async def load_profiles(self) -> list[dict]:
        """Profile bodies for pipeline warm-start (BehaviorProfile.from_dict)."""
        docs = await BehaviorProfileDoc.find_all().to_list()
        return [
            {
                "device_id": d.id,
                "n_events": d.n_events,
                "first_seen": d.first_seen,
                "last_seen": d.last_seen,
                "stats": d.stats,
            }
            for d in docs
        ]

    async def save_risk(self, breakdown, client_id: str = "", org_unit_id: str | None = None) -> None:
        """breakdown: services/analytics/risk.RiskBreakdown"""
        doc = await DeviceRisk.get(breakdown.device_id)
        if doc is None:
            doc = DeviceRisk(id=breakdown.device_id, client_id=client_id)
        doc.client_id = client_id or doc.client_id
        doc.org_unit_id = org_unit_id if org_unit_id is not None else doc.org_unit_id
        doc.risk = breakdown.risk
        doc.level = breakdown.level
        doc.rule_component = breakdown.rule_component
        doc.ml_component = breakdown.ml_component
        doc.profile_component = breakdown.profile_component
        doc.active_anomalies = breakdown.active_anomalies
        doc.top_deviations = breakdown.top_deviations
        doc.ml_scores = breakdown.ml_scores
        doc.computed_at = breakdown.at
        doc.updated_at = datetime.now(timezone.utc)
        await doc.save()
