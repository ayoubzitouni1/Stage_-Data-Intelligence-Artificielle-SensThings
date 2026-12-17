"""Dashboard endpoints for the V3 correlation engine.

  GET   /api/v1/correlation/incidents      — persisted correlated incidents
  PATCH /api/v1/correlation/incidents/{id} — acknowledge / resolve
  GET   /api/v1/correlation/patterns       — active sequence-pattern catalog
  GET   /api/v1/correlation/graph          — correlation graph over recent anomalies

The graph is rebuilt on demand from recent persisted anomalies through the
same CorrelationEngine the worker runs — one implementation, two views.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.middleware.tenant import get_client_id
from app.models.anomaly import Anomaly
from app.models.correlated_incident import CorrelatedIncidentDoc
from app.schemas.response import ResponseEnvelope
from app.services.analytics.correlation import CorrelationEngine
from app.services.anomaly_bridge import document_to_anomaly
from app.services.scope import get_subtree_ids

router = APIRouter(prefix="/api/v1/correlation", tags=["dashboard-correlation"])


@router.get("/incidents")
@require_permission("can_view_devices")
async def list_incidents(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    kind: str | None = Query(default=None, pattern="^(sequence|collaborative|cascade)$"),
    severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
    status: str | None = Query(default=None, pattern="^(open|acknowledged|resolved)$"),
    limit: int = Query(default=100, ge=1, le=500),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    query: dict = {"client_id": client_id}
    if kind:
        query["kind"] = kind
    if severity:
        query["severity"] = severity
    if status:
        query["status"] = status
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        query["org_unit_id"] = {"$in": allowed}

    docs = await CorrelatedIncidentDoc.find(query).sort("-detected_at").limit(limit).to_list()
    return ResponseEnvelope.ok(
        data={"items": [d.model_dump() for d in docs]},
        request_id=getattr(request.state, "request_id", None),
    )


class IncidentUpdate(BaseModel):
    status: str = Field(pattern="^(open|acknowledged|resolved)$")


@router.patch("/incidents/{incident_id}")
@require_permission("can_view_devices")
async def update_incident(
    incident_id: str,
    body: IncidentUpdate,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")
    doc = await CorrelatedIncidentDoc.find_one(
        CorrelatedIncidentDoc.id == incident_id, CorrelatedIncidentDoc.client_id == client_id
    )
    if not doc:
        raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        if doc.org_unit_id not in allowed:
            raise HTTPException(status_code=404, detail="RESOURCE_NOT_FOUND")
    doc.status = body.status
    await doc.save()
    return ResponseEnvelope.ok(
        data=doc.model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/patterns")
@require_permission("can_view_devices")
async def list_patterns(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    return ResponseEnvelope.ok(
        data={"patterns": CorrelationEngine().describe_patterns()},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/graph")
@require_permission("can_view_devices")
async def get_graph(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    hours_back: int = Query(default=24, ge=1, le=24 * 7),
    limit: int = Query(default=1000, ge=10, le=5000),
) -> ResponseEnvelope:
    client_id = get_client_id(current_user)
    if not client_id:
        raise HTTPException(status_code=400, detail="Client context required")

    since = datetime.utcnow() - timedelta(hours=hours_back)
    query: dict = {"client_id": client_id, "detected_at": {"$gte": since}}
    if current_user.org_unit_id:
        allowed = await get_subtree_ids(client_id, current_user.org_unit_id)
        query["org_unit_id"] = {"$in": allowed}

    docs = await Anomaly.find(query).sort("+detected_at").limit(limit).to_list()
    engine = CorrelationEngine()
    incidents = engine.feed([document_to_anomaly(d) for d in docs], datetime.utcnow())
    return ResponseEnvelope.ok(
        data={
            "graph": engine.graph().to_dict(),
            "n_anomalies": len(docs),
            "n_incidents": len(incidents),
            "since": since,
        },
        request_id=getattr(request.state, "request_id", None),
    )
