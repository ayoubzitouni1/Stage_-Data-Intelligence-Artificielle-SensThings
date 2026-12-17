"""Dashboard endpoints for the V3 digital twin.

  GET /api/v1/digital-twin/rooms                       — rooms with snapshots
  GET /api/v1/digital-twin/rooms/{room_id}             — latest room state
  GET /api/v1/digital-twin/rooms/{room_id}/snapshots   — snapshot index
  GET /api/v1/digital-twin/rooms/{room_id}/replay      — journal for replay

Replay contract: the endpoint returns TwinEvent records reconstructed from
persisted position fixes + anomalies over the requested window. The frontend
(or the demo) feeds them to a ReplayEngine — the same class the backend
uses — for play/pause/seek/speed navigation.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.anomaly import Anomaly
from app.models.position_fix import PositionFix
from app.models.twin_snapshot import TwinSnapshotDoc
from app.schemas.response import ResponseEnvelope
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/digital-twin", tags=["dashboard-digital-twin"])

_MAX_JOURNAL = 5000


async def _check_room_scope(client_id: str, current_user: CurrentUser, room_id: str) -> None:
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if room_id not in allowed:
            raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")


@router.get("/rooms")
@require_permission("can_view_devices")
async def list_rooms(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    query: dict = {"client_id": client_id}
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        query["room_id"] = {"$in": allowed}
    room_ids = await TwinSnapshotDoc.find(query).distinct("room_id")
    return ResponseEnvelope.ok(
        data={"rooms": sorted(room_ids)},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/rooms/{room_id}")
@require_permission("can_view_devices")
async def get_room_state(
    room_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_room_scope(client_id, current_user, room_id)

    doc = (
        await TwinSnapshotDoc.find(
            TwinSnapshotDoc.client_id == client_id, TwinSnapshotDoc.room_id == room_id
        )
        .sort("-taken_at").limit(1).to_list()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    snap = doc[0]
    return ResponseEnvelope.ok(
        data={"room_id": room_id, "seq": snap.seq, "taken_at": snap.taken_at, "state": snap.state},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/rooms/{room_id}/snapshots")
@require_permission("can_view_devices")
async def list_snapshots(
    room_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    limit: int = Query(default=50, ge=1, le=200),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_room_scope(client_id, current_user, room_id)

    docs = (
        await TwinSnapshotDoc.find(
            TwinSnapshotDoc.client_id == client_id, TwinSnapshotDoc.room_id == room_id
        )
        .sort("-taken_at").limit(limit).to_list()
    )
    return ResponseEnvelope.ok(
        data={"items": [{"seq": d.seq, "taken_at": d.taken_at, "id": d.id} for d in docs]},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/rooms/{room_id}/replay")
@require_permission("can_view_devices")
async def get_replay_journal(
    room_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    hours_back: int = Query(default=2, ge=1, le=48, description="Window when since is not set"),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    await _check_room_scope(client_id, current_user, room_id)

    until = until or datetime.utcnow()
    since = since or (until - timedelta(hours=hours_back))

    fixes = (
        await PositionFix.find({
            "client_id": client_id, "org_unit_id": room_id,
            "timestamp": {"$gte": since, "$lt": until},
        })
        .sort("+timestamp").limit(_MAX_JOURNAL).to_list()
    )
    anomalies = (
        await Anomaly.find({
            "client_id": client_id, "org_unit_id": room_id,
            "detected_at": {"$gte": since, "$lt": until},
        })
        .sort("+detected_at").limit(_MAX_JOURNAL).to_list()
    )

    journal = [
        {
            "t": f.timestamp,
            "room_id": room_id,
            "kind": "position",
            "payload": {
                "device_id": f.device_id,
                "timestamp": f.timestamp,
                "position": {"x": f.x, "y": f.y},
                "confidence": f.confidence,
                "error_m": f.error_m,
                "accuracy_m": f.accuracy_m,
                "heading_deg": f.heading_deg,
                "speed_mps": f.speed_mps,
                "accel_mps2": f.accel_mps2,
                "method": f.method,
                "sources": f.sources,
            },
        }
        for f in fixes
    ] + [
        {
            "t": a.detected_at,
            "room_id": room_id,
            "kind": "anomaly",
            "payload": {
                "id": a.id,
                "kind": "zone" if a.category == "zone" else "anomaly",
                "rule_id": a.rule_id,
                "device_ids": [a.device_id],
                "severity": a.severity,
                "title": a.title,
                "message": a.message,
                "t": a.detected_at,
            },
        }
        for a in anomalies
    ]
    journal.sort(key=lambda e: e["t"])

    return ResponseEnvelope.ok(
        data={
            "room_id": room_id,
            "since": since,
            "until": until,
            "n_events": len(journal),
            "journal": journal[:_MAX_JOURNAL],
        },
        request_id=getattr(request.state, "request_id", None),
    )
