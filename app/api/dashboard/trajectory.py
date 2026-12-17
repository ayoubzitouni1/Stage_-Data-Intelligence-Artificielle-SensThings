"""Dashboard endpoints for V3 trajectory analytics.

  GET /api/v1/trajectory/{device_id} — movement stats + (downsampled) path

The trajectory is rebuilt from persisted position fixes at request time (the
worker's in-memory Trajectory is per-process), through the same
TrajectoryAnalyzer the worker uses — one metrics implementation, two views.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.device import Device
from app.models.position_fix import PositionFix
from app.schemas.response import ResponseEnvelope
from app.services.localization import Trajectory, TrajectoryAnalyzer
from app.services.localization.models import PositionEstimate
from app.services.anomaly.events import Position
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/trajectory", tags=["dashboard-trajectory"])


@router.get("/{device_id}")
@require_permission("can_view_devices")
async def get_trajectory(
    device_id: str,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    limit: int = Query(default=1000, ge=10, le=2000, description="Max fixes analysed"),
    points: int = Query(default=200, ge=10, le=1000, description="Max path points returned"),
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
    docs.reverse()  # chronological

    trajectory = Trajectory(device_id=device_id, max_points=limit)
    for d in docs:
        trajectory.add(PositionEstimate(
            device_id=d.device_id,
            timestamp=d.timestamp,
            position=Position(x=d.x, y=d.y),
            confidence=d.confidence,
            error_m=d.error_m,
            accuracy_m=d.accuracy_m,
            heading_deg=d.heading_deg,
            speed_mps=d.speed_mps,
            accel_mps2=d.accel_mps2,
        ))
    stats = TrajectoryAnalyzer().analyze(trajectory)

    # Downsample the path for the payload (stats are computed on ALL fixes).
    pts = list(trajectory.points)
    step = max(1, len(pts) // points)
    sampled = pts[::step][-points:]

    return ResponseEnvelope.ok(
        data={
            "device_id": device_id,
            "stats": stats.as_dict(),
            "path": [
                {"t": p.t, "x": p.x, "y": p.y, "speed_mps": p.speed_mps}
                for p in sampled
            ],
        },
        request_id=getattr(request.state, "request_id", None),
    )
