"""Dashboard endpoints for the V3 LSTM temporal detector (read-only).

  GET /api/v1/lstm/status — flag, model availability, rule description
  GET /api/v1/lstm/config — active configuration of the loaded model

The model artifact is loaded lazily and cached per process; training happens
offline via `python -m app.services.analytics.ml.lstm.train_cli`.
"""

import logging

from fastapi import APIRouter, Depends, Request

from app.config import settings
from app.middleware.auth import CurrentUser, get_current_user, require_permission
from app.schemas.response import ResponseEnvelope

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/lstm", tags=["dashboard-lstm"])

_cache: dict = {"dir": None, "predictor": None, "error": None}


def _load_cached():
    """Load the predictor once per process (invalidated when the dir changes)."""
    if _cache["dir"] == settings.LSTM_MODEL_DIR:
        return _cache["predictor"], _cache["error"]
    _cache["dir"] = settings.LSTM_MODEL_DIR
    _cache["predictor"], _cache["error"] = None, None
    if settings.LSTM_MODEL_DIR:
        try:
            from app.services.analytics.ml.lstm import load_predictor

            _cache["predictor"] = load_predictor(settings.LSTM_MODEL_DIR)
        except Exception as e:  # missing dir, feature mismatch, corrupt file
            _cache["error"] = str(e)
            logger.warning("LSTM model not loadable: %s", e)
    return _cache["predictor"], _cache["error"]


@router.get("/status")
@require_permission("can_view_devices")
async def lstm_status(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    predictor, error = _load_cached()
    return ResponseEnvelope.ok(
        data={
            "enabled": settings.LSTM_ENABLED,
            "model_dir": settings.LSTM_MODEL_DIR or None,
            "model_loaded": predictor is not None,
            "load_error": error,
            "rule_id": "ML_LSTM_TEMPORAL_ANOMALY",
            "title": "Anomalie temporelle (LSTM)",
        },
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/config")
@require_permission("can_view_devices")
async def lstm_config(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> ResponseEnvelope:
    predictor, error = _load_cached()
    if predictor is not None and getattr(predictor, "config", None) is not None:
        from dataclasses import asdict

        cfg = predictor.config
        config = asdict(cfg) if hasattr(cfg, "__dataclass_fields__") else dict(vars(cfg))
    else:
        from app.services.analytics.ml.lstm import LSTMConfig
        from dataclasses import asdict

        config = {"defaults": True, **asdict(LSTMConfig())}
    return ResponseEnvelope.ok(
        data={"config": config, "load_error": error},
        request_id=getattr(request.state, "request_id", None),
    )
