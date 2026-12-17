"""Redis Pub/Sub publishers for V3 intelligence events.

Deliberately a SEPARATE module from services/pubsub.py: V3 never modifies
V2 wire code. Every V3 event rides the existing devices:{client_id} channel
with a new `type` discriminator, so the WebSocket pod subscriber and its
client/org_unit fan-out apply unchanged — the frontend opts in by filtering
on the new types:

  device.position           — one filtered position estimate
  device.trajectory         — trajectory stats refresh for one device
  device.risk.live          — live risk level change (V3 push variant)
  device.heatmap            — heatmap layer refresh hint (payload = summary)
  device.digital_twin       — twin room state refresh hint
  device.incident.correlated — correlated incident (sequence/collab/cascade)
"""

import json
import logging
from typing import Any

from app.database import get_redis
from app.metrics import redis_publish_total

logger = logging.getLogger(__name__)


async def _publish(client_id: str, message: dict[str, Any]) -> None:
    redis = get_redis()
    channel = f"devices:{client_id}"
    await redis.publish(channel, json.dumps(message))
    redis_publish_total.labels(channel_type="devices").inc()
    logger.debug("Published %s to %s", message.get("type"), channel)


async def publish_position(
    client_id: str,
    device_id: str,
    org_unit_id: str | None,
    *,
    x: float,
    y: float,
    confidence: float,
    error_m: float,
    speed_mps: float | None,
    heading_deg: float | None,
    method: str,
    timestamp: str,
) -> None:
    await _publish(client_id, {
        "type": "device.position",
        "data": {
            "device_id": device_id,
            "org_unit_id": org_unit_id,
            "x": x,
            "y": y,
            "confidence": confidence,
            "error_m": error_m,
            "speed_mps": speed_mps,
            "heading_deg": heading_deg,
            "method": method,
            "timestamp": timestamp,
        },
    })


async def publish_trajectory(
    client_id: str,
    device_id: str,
    org_unit_id: str | None,
    *,
    stats: dict,
) -> None:
    await _publish(client_id, {
        "type": "device.trajectory",
        "data": {"device_id": device_id, "org_unit_id": org_unit_id, **stats},
    })


async def publish_risk_live(
    client_id: str,
    device_id: str,
    org_unit_id: str | None,
    *,
    risk: float,
    level: str,
    previous_level: str | None,
    at: str,
) -> None:
    await _publish(client_id, {
        "type": "device.risk.live",
        "data": {
            "device_id": device_id,
            "org_unit_id": org_unit_id,
            "risk": risk,
            "level": level,
            "previous_level": previous_level,
            "at": at,
        },
    })


async def publish_heatmap(
    client_id: str,
    org_unit_id: str | None,
    *,
    kind: str,
    summary: dict,
) -> None:
    await _publish(client_id, {
        "type": "device.heatmap",
        "data": {"org_unit_id": org_unit_id, "kind": kind, "summary": summary},
    })


async def publish_twin(
    client_id: str,
    room_id: str,
    *,
    seq: int,
    taken_at: str,
    n_devices: int,
    n_incidents: int,
) -> None:
    """Refresh hint only — full room state is fetched via the REST API (a
    twin state can be hundreds of KB; the WS stays light)."""
    await _publish(client_id, {
        "type": "device.digital_twin",
        "data": {
            "room_id": room_id,
            "seq": seq,
            "taken_at": taken_at,
            "n_devices": n_devices,
            "n_incidents": n_incidents,
        },
    })


async def publish_correlated_incident(
    client_id: str,
    org_unit_id: str | None,
    *,
    incident_id: str,
    kind: str,
    pattern_id: str | None,
    device_ids: list[str],
    score: float,
    severity: str,
    title: str,
    message: str,
    detected_at: str,
) -> None:
    await _publish(client_id, {
        "type": "device.incident.correlated",
        "data": {
            "incident_id": incident_id,
            "org_unit_id": org_unit_id,
            "kind": kind,
            "pattern_id": pattern_id,
            "device_ids": device_ids,
            "score": score,
            "severity": severity,
            "title": title,
            "message": message,
            "detected_at": detected_at,
        },
    })
