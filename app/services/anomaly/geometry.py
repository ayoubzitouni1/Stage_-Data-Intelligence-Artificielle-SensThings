"""Geometry helpers for movement and zone rules. Pure functions, no state."""

import math

from app.services.anomaly.events import Position, ZoneDef


def distance_m(a: Position, b: Position) -> float:
    """Euclidean distance in meters between two room-plan positions."""
    return math.hypot(b.x - a.x, b.y - a.y)


def speed_mps(a: Position, b: Position, dt_s: float) -> float | None:
    """Average speed between two positions; None if dt is not positive."""
    if dt_s <= 0:
        return None
    return distance_m(a, b) / dt_s


def heading_deg(a: Position, b: Position) -> float | None:
    """Direction of travel a→b in degrees [0, 360); None if no displacement."""
    dx, dy = b.x - a.x, b.y - a.y
    if dx == 0 and dy == 0:
        return None
    return math.degrees(math.atan2(dy, dx)) % 360.0


def angle_diff_deg(h1: float, h2: float) -> float:
    """Smallest absolute angle between two headings, in [0, 180]."""
    d = abs(h1 - h2) % 360.0
    return d if d <= 180.0 else 360.0 - d


def point_in_polygon(p: Position, polygon: list[tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon test (crossing number).

    Points exactly on an edge may fall on either side — acceptable for
    zone checks at this precision (zones should be drawn with margins).
    """
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > p.y) != (yj > p.y):
            x_cross = (xj - xi) * (p.y - yi) / (yj - yi) + xi
            if p.x < x_cross:
                inside = not inside
        j = i
    return inside


def zones_for_event(zones: list[ZoneDef], org_unit_id: str | None) -> list[ZoneDef]:
    """Zones applicable to a device: global zones + zones of its org_unit."""
    return [z for z in zones if z.org_unit_id is None or z.org_unit_id == org_unit_id]
