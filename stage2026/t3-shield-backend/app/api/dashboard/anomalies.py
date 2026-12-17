"""Dashboard endpoints for the anomaly engine: list, catalog, acknowledge.

Auth follows the platform rules: client_id from JWT only, org_unit subtree
clamp for scoped users, standard response envelope, audit on status changes.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.anomaly import Anomaly
from app.schemas.anomaly import AnomalyOut, AnomalyStatusUpdate, RuleCatalogEntry
from app.schemas.response import ResponseEnvelope
from app.services.anomaly.rules import build_default_rules
from app.services.audit import write_audit_log
from app.services.scope import get_subtree_ids
from app.utils.client_ip import get_client_ip

router = APIRouter(prefix="/api/v1/anomalies", tags=["dashboard-anomalies"])


@router.get("/rules")
@require_permission("can_view_devices")
async def list_rules(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    """Static catalog of the rules the engine runs (for filters/legend in the UI)."""
    catalog = [RuleCatalogEntry(**r.describe()).model_dump() for r in build_default_rules()]
    return ResponseEnvelope.ok(
        data={"rules": catalog},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("")
@require_permission("can_view_devices")
async def list_anomalies(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    device_id: str | None = Query(default=None),
    org_unit_id: str | None = Query(default=None),
    severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
    status: str | None = Query(default=None, pattern="^(open|acknowledged|resolved)$"),
    category: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    query: dict = {"client_id": client_id}

    # Scope clamp: a scoped user only sees anomalies inside their subtree.
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if org_unit_id:
            if org_unit_id not in allowed:
                raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
            query["org_unit_id"] = org_unit_id
        else:
            query["org_unit_id"] = {"$in": allowed}
    elif org_unit_id:
        query["org_unit_id"] = org_unit_id

    if device_id:
        query["device_id"] = device_id
    if severity:
        query["severity"] = severity
    if status:
        query["status"] = status
    if category:
        query["category"] = category
    if date_from or date_to:
        rng: dict = {}
        if date_from:
            rng["$gte"] = date_from.replace(tzinfo=None) if date_from.tzinfo else date_from
        if date_to:
            rng["$lte"] = date_to.replace(tzinfo=None) if date_to.tzinfo else date_to
        query["detected_at"] = rng

    total = await Anomaly.find(query).count()
    docs = (
        await Anomaly.find(query)
        .sort("-detected_at")
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list()
    )

    items = [AnomalyOut(**doc.model_dump()).model_dump() for doc in docs]
    return ResponseEnvelope.ok(
        data={"items": items, "total": total, "page": page, "page_size": page_size},
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{anomaly_id}")
@require_permission("can_view_devices")
async def update_anomaly_status(
    anomaly_id: str,
    body: AnomalyStatusUpdate,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    anomaly = await Anomaly.find_one(Anomaly.id == anomaly_id, Anomaly.client_id == client_id)
    if not anomaly:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")

    # Scope clamp on write too.
    if current_user.org_unit_id and anomaly.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if anomaly.org_unit_id not in allowed:
            raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")

    anomaly.status = body.status
    if body.status == "acknowledged":
        anomaly.acknowledged_by = current_user.user_id
        anomaly.acknowledged_at = datetime.now(timezone.utc)
    anomaly.updated_at = datetime.now(timezone.utc)
    await anomaly.save()

    await write_audit_log(
        client_id=client_id,
        entity_type="anomaly",
        entity_id=anomaly_id,
        action=f"anomaly_status_{body.status}",
        actor_id=current_user.user_id,
        actor_type="user",
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )

    return ResponseEnvelope.ok(
        data=AnomalyOut(**anomaly.model_dump()).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )
