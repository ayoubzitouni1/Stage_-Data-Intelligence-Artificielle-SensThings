"""Dashboard endpoints for V3 heatmaps.

  GET /api/v1/heatmaps — density grid for a room, built on demand from
      persisted data and rendered as json | geojson | png.

kind=movement : from position_fixes (x/y meters)
kind=anomaly  : from anomalies, placed at each device's last known fix
kind=rf       : from individual_analyses detections, seat label "col.row"
                mapped to a 1 m grid pitch (approximation until seat plans
                carry real coordinates — flagged in the payload)

Building on demand (bounded queries) keeps the API stateless — the worker's
in-memory accumulation feeds the live WebSocket hints, not this endpoint.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from app.config import settings
from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.anomaly import Anomaly
from app.models.individual_analysis import IndividualAnalysis
from app.models.position_fix import PositionFix
from app.schemas.response import ResponseEnvelope
from app.services.analytics.heatmap.builder import HeatmapBuilder, HeatmapConfig, HeatmapKey
from app.services.analytics.heatmap.export import to_geojson, to_json, to_png
from app.services.anomaly.events import Position, Severity
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/heatmaps", tags=["dashboard-heatmaps"])

_MAX_DOCS = 5000  # per-source query bound


def _builder() -> HeatmapBuilder:
    return HeatmapBuilder(HeatmapConfig(
        room_width_m=settings.LOCALIZATION_ROOM_WIDTH_M,
        room_height_m=settings.LOCALIZATION_ROOM_HEIGHT_M,
    ))


async def _org_scope(client_id: str, current_user: CurrentUser, org_unit_id: str | None) -> list[str] | None:
    """Returns the allowed org_unit ids for the query, or None for 'all'."""
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if org_unit_id:
            if org_unit_id not in allowed:
                raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
            return [org_unit_id]
        return allowed
    return [org_unit_id] if org_unit_id else None


@router.get("", response_model=None)  # PNG bytes or JSON envelope
@require_permission("can_view_devices")
async def get_heatmap(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    kind: str = Query(default="movement", pattern="^(movement|anomaly|rf)$"),
    org_unit_id: str | None = Query(default=None),
    day: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    hour: int | None = Query(default=None, ge=0, le=23),
    band: str | None = Query(default=None),
    hours_back: int = Query(default=24, ge=1, le=24 * 14, description="Data window when day is not set"),
    format: str = Query(default="json", pattern="^(json|geojson|png)$"),
) -> Response | ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    allowed = await _org_scope(client_id, current_user, org_unit_id)

    if day:
        since = datetime.fromisoformat(day)
        until = since + timedelta(days=1)
    else:
        until = datetime.utcnow()
        since = until - timedelta(hours=hours_back)

    builder = _builder()
    scope = org_unit_id or "all"
    approximation = None

    if kind == "movement":
        query: dict = {"client_id": client_id, "timestamp": {"$gte": since, "$lt": until}}
        if allowed is not None:
            query["org_unit_id"] = {"$in": allowed}
        docs = await PositionFix.find(query).sort("-timestamp").limit(_MAX_DOCS).to_list()
        for d in docs:
            builder.add_position(d.org_unit_id or scope, Position(x=d.x, y=d.y), d.timestamp)

    elif kind == "anomaly":
        query = {"client_id": client_id, "detected_at": {"$gte": since, "$lt": until}}
        if allowed is not None:
            query["org_unit_id"] = {"$in": allowed}
        docs = await Anomaly.find(query).sort("-detected_at").limit(_MAX_DOCS).to_list()
        # Place each anomaly at the device's last known fix (best effort).
        device_ids = list({d.device_id for d in docs})
        fixes: dict[str, PositionFix] = {}
        if device_ids:
            fix_docs = (
                await PositionFix.find({"client_id": client_id, "device_id": {"$in": device_ids}})
                .sort("-timestamp").limit(_MAX_DOCS).to_list()
            )
            for f in fix_docs:
                fixes.setdefault(f.device_id, f)
        for d in docs:
            f = fixes.get(d.device_id)
            pos = Position(x=f.x, y=f.y) if f else None
            builder.add_anomaly(d.org_unit_id or scope, pos, d.detected_at, Severity(d.severity))

    else:  # rf
        query = {"client_id": client_id, "detected_at": {"$gte": since, "$lt": until}}
        docs = await IndividualAnalysis.find(query).sort("-detected_at").limit(_MAX_DOCS).to_list()
        approximation = "seat-grid"  # "col.row" mapped to a 1 m pitch grid
        for d in docs:
            pos = None
            try:
                col, row = d.position.split(".")
                pos = Position(x=float(col), y=float(row))
            except (ValueError, AttributeError):
                pass
            for det in d.detections:
                builder.add_rf(scope, pos, d.detected_at, det.frequency_mhz, det.power_dbm, band=det.band)

    grid = builder.query(kind, scope, day=day, hour=hour, band=band)
    key = HeatmapKey(kind=kind, scope_id=scope, day=day, hour=hour, band=band)

    if format == "png":
        return Response(content=to_png(grid), media_type="image/png")
    if format == "geojson":
        return ResponseEnvelope.ok(
            data=to_geojson(grid, key),
            request_id=getattr(request.state, "request_id", None),
        )
    payload = to_json(grid, key, unpositioned=builder.unpositioned_count(kind, scope))
    payload["window"] = {"since": since.isoformat(), "until": until.isoformat()}
    if approximation:
        payload["approximation"] = approximation
    return ResponseEnvelope.ok(
        data=payload,
        request_id=getattr(request.state, "request_id", None),
    )
