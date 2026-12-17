"""Dashboard endpoints for the behavioural analytics platform (V2).

  GET /api/v1/analytics/risk                 — risk snapshots, highest first
  GET /api/v1/analytics/risk/{device_id}     — full breakdown for one device
  GET /api/v1/analytics/profile/{device_id}  — behavioural profile (baselines)
  GET /api/v1/analytics/timeline/{device_id} — merged event timeline

Auth: same platform rules as everywhere — client_id from JWT, org_unit
subtree clamp for scoped users, standard envelope, can_view_devices.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.anomaly import Anomaly
from app.models.behavior_profile import BehaviorProfileDoc
from app.models.device import Device
from app.models.device_heartbeat import DeviceHeartbeat
from app.models.device_risk import DeviceRisk
from app.schemas.response import ResponseEnvelope
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/analytics", tags=["dashboard-analytics"])


async def _check_device_scope(client_id: str, current_user: CurrentUser, device_id: str) -> Device:
    """404 if the device doesn't exist for this client or sits outside the
    caller's org_unit subtree."""
    device = await Device.find_one(Device.id == device_id, Device.client_id == client_id)
    if not device:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if device.org_unit_id not in allowed:
            raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    return device


@router.get("/risk")
@require_permission("can_view_devices")
async def list_risk(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    level: str | None = Query(default=None, pattern="^(normal|elevated|high|critical)$"),
    limit: int = Query(default=100, ge=1, le=500),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    query: dict = {"client_id": client_id}
    if level:
        query["level"] = level
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        query["org_unit_id"] = {"$in": allowed}

    docs = await DeviceRisk.find(query).sort("-risk").limit(limit).to_list()
    return ResponseEnvelope.ok(
        data={"items": [d.model_dump() for d in docs]},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/risk/{device_id}")
@require_permission("can_view_devices")
async def get_risk(
    device_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_device_scope(client_id, current_user, device_id)

    doc = await DeviceRisk.find_one(DeviceRisk.id == device_id, DeviceRisk.client_id == client_id)
    if not doc:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    return ResponseEnvelope.ok(
        data=doc.model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/profile/{device_id}")
@require_permission("can_view_devices")
async def get_profile(
    device_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_device_scope(client_id, current_user, device_id)

    doc = await BehaviorProfileDoc.find_one(
        BehaviorProfileDoc.id == device_id, BehaviorProfileDoc.client_id == client_id
    )
    if not doc:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")

    # Render Welford accumulators as human-readable baselines.
    baselines = {}
    for feature, w in (doc.stats or {}).items():
        count = int(w.get("count", 0))
        mean = float(w.get("mean", 0.0))
        std = (float(w.get("m2", 0.0)) / (count - 1)) ** 0.5 if count >= 2 else 0.0
        baselines[feature] = {"count": count, "mean": round(mean, 3), "std": round(std, 3)}

    return ResponseEnvelope.ok(
        data={
            "device_id": doc.id,
            "n_events": doc.n_events,
            "first_seen": doc.first_seen,
            "last_seen": doc.last_seen,
            "baselines": baselines,
        },
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/timeline/{device_id}")
@require_permission("can_view_devices")
async def get_timeline(
    device_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    limit: int = Query(default=100, ge=1, le=500),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_device_scope(client_id, current_user, device_id)

    # The production timeline is a VIEW over persisted data: recent anomalies
    # + heartbeat summaries, merged chronologically. (The worker's in-memory
    # timeline is per-process; the API rebuilds an equivalent from Mongo.)
    anomalies = (
        await Anomaly.find(Anomaly.client_id == client_id, Anomaly.device_id == device_id)
        .sort("-detected_at").limit(limit).to_list()
    )
    heartbeats = (
        await DeviceHeartbeat.find(
            DeviceHeartbeat.client_id == client_id, DeviceHeartbeat.device_id == device_id
        )
        .sort("-timestamp").limit(limit).to_list()
    )

    entries = [
        {
            "t": a.detected_at,
            "kind": "anomaly",
            "title": a.title,
            "detail": a.message,
            "severity": a.severity,
            "data": {"rule_id": a.rule_id, "anomaly_id": a.id, **({"explanation": a.details["explanation"]} if "explanation" in (a.details or {}) else {})},
        }
        for a in anomalies
    ] + [
        {
            "t": hb.timestamp,
            "kind": "telemetry",
            "title": "Télémétrie",
            "detail": f"batterie {hb.mobile_battery_level}% · device={hb.device_status} · app={hb.app_status}",
            "severity": None,
            "data": {"battery": hb.mobile_battery_level, "mobile": hb.mobile, "actif": hb.actif},
        }
        for hb in heartbeats
    ]
    entries.sort(key=lambda e: e["t"], reverse=True)

    return ResponseEnvelope.ok(
        data={"device_id": device_id, "entries": entries[:limit]},
        request_id=getattr(request.state, "request_id", None),
    )
