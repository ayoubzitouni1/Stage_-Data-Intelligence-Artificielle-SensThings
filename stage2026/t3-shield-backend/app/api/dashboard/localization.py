"""Dashboard endpoints for the V3 localization layer.

  GET /api/v1/localization/status                 — flags + engine config
  GET /api/v1/localization/positions              — latest fix per device
  GET /api/v1/localization/positions/{device_id}  — fix history for one device

Auth: platform rules — client_id from JWT, org_unit subtree clamp, standard
envelope, can_view_devices. Read-only: fixes are produced by the V3 worker.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.config import settings
from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.device import Device
from app.models.position_fix import PositionFix
from app.schemas.response import ResponseEnvelope
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/localization", tags=["dashboard-localization"])


async def _scoped_query(client_id: str, current_user: CurrentUser) -> dict:
    query: dict = {"client_id": client_id}
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        query["org_unit_id"] = {"$in": allowed}
    return query


@router.get("/status")
@require_permission("can_view_devices")
async def status(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    return ResponseEnvelope.ok(
        data={
            "localization_enabled": settings.LOCALIZATION_ENABLED,
            "kalman_enabled": settings.KALMAN_ENABLED,
            "room_width_m": settings.LOCALIZATION_ROOM_WIDTH_M,
            "room_height_m": settings.LOCALIZATION_ROOM_HEIGHT_M,
            "source": "simulated",  # switches to "firmware" with the real data contract
        },
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/positions")
@require_permission("can_view_devices")
async def latest_positions(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    org_unit_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    query = await _scoped_query(client_id, current_user)
    if org_unit_id:
        query["org_unit_id"] = org_unit_id

    # Latest fix per device: scan recent fixes newest-first, keep the first
    # occurrence of each device. Bounded by 5× limit to stay cheap.
    docs = await PositionFix.find(query).sort("-timestamp").limit(limit * 5).to_list()
    latest: dict[str, PositionFix] = {}
    for d in docs:
        if d.device_id not in latest:
            latest[d.device_id] = d
        if len(latest) >= limit:
            break
    return ResponseEnvelope.ok(
        data={"items": [d.model_dump() for d in latest.values()]},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/positions/{device_id}")
@require_permission("can_view_devices")
async def position_history(
    device_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    limit: int = Query(default=500, ge=1, le=2000),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    device = await Device.find_one(Device.id == device_id, Device.client_id == client_id)
    if not device:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if device.org_unit_id not in allowed:
            raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")

    docs = (
        await PositionFix.find(
            PositionFix.client_id == client_id, PositionFix.device_id == device_id
        )
        .sort("-timestamp").limit(limit).to_list()
    )
    return ResponseEnvelope.ok(
        data={"device_id": device_id, "items": [d.model_dump() for d in reversed(docs)]},
        request_id=getattr(request.state, "request_id", None),
    )
