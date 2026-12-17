"""Dashboard endpoints for the V3 MLOps layer (read-only).

  GET /api/v1/mlops/status — drift report + champions + recent runs
  GET /api/v1/mlops/models — registry versions per model
  GET /api/v1/mlops/runs   — experiment run history

All data comes from the MLOPS_ROOT filesystem written by the worker/CLI
(layout: registry/ experiments/ datasets/ drift/). Retraining is triggered by
the worker's orchestrator, never by an HTTP request — the API observes.
"""

import json
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.config import settings
from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.schemas.response import ResponseEnvelope

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/mlops", tags=["dashboard-mlops"])


def _registry_root() -> str:
    return os.path.join(settings.MLOPS_ROOT, "registry")


def _experiments_root() -> str:
    return os.path.join(settings.MLOPS_ROOT, "experiments")


def _load_drift() -> dict | None:
    path = os.path.join(settings.MLOPS_ROOT, "drift", "latest.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _model_names() -> list[str]:
    root = _registry_root()
    if not os.path.isdir(root):
        return []
    return sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))


@router.get("/status")
@require_permission("can_view_devices")
async def mlops_status(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    champions: dict = {}
    recent_runs: list = []
    names = _model_names()
    try:
        if names:
            from app.services.analytics.mlops import ModelRegistry

            registry = ModelRegistry(_registry_root())
            for name in names:
                champ = registry.get_champion(name)
                champions[name] = champ if isinstance(champ, dict) else getattr(champ, "__dict__", str(champ)) if champ else None
        if os.path.isdir(_experiments_root()):
            from app.services.analytics.mlops import ExperimentTracker

            recent_runs = ExperimentTracker(_experiments_root()).list_runs()[:10]
    except Exception:
        logger.exception("MLOps status assembly failed (partial response)")

    return ResponseEnvelope.ok(
        data={
            "enabled": settings.MLOPS_ENABLED,
            "root": settings.MLOPS_ROOT,
            "drift": _load_drift(),
            "champions": champions,
            "recent_runs": recent_runs,
        },
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/models")
@require_permission("can_view_devices")
async def mlops_models(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    models: dict = {}
    names = _model_names()
    if names:
        try:
            from app.services.analytics.mlops import ModelRegistry

            registry = ModelRegistry(_registry_root())
            for name in names:
                models[name] = registry.list_versions(name)
        except Exception:
            logger.exception("MLOps registry listing failed")
    return ResponseEnvelope.ok(
        data={"models": models},
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/runs")
@require_permission("can_view_devices")
async def mlops_runs(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    name: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> ResponseEnvelope:
    runs: list = []
    if os.path.isdir(_experiments_root()):
        try:
            from app.services.analytics.mlops import ExperimentTracker

            runs = ExperimentTracker(_experiments_root()).list_runs(name)[:limit]
        except Exception:
            logger.exception("MLOps run listing failed")
    return ResponseEnvelope.ok(
        data={"items": runs},
        request_id=getattr(request.state, "request_id", None),
    )
