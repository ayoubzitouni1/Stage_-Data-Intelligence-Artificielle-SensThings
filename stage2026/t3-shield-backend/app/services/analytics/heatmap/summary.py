"""Heatmap rollups for the future dashboard API.

Design decisions:

- **Plain dicts, not Pydantic.** These structures go straight into a
  ``ResponseEnvelope`` by the (future) heatmaps router; keeping them as
  dicts avoids coupling the pure core to the API layer, matching how the
  V2 analytics modules hand results to their routers.
- **Read-time aggregation.** Rollups iterate the builder's stored keys and
  reuse the per-key grid totals — no extra state is maintained on write.
- **English keys, French labels.** Dict keys are machine contract (English);
  the ``label`` field carries the user-facing French string, matching the
  V1/V2 convention (French UI strings, English code).
- **Top hot cells carry coordinates** (cell center in meters + bounds) so
  the frontend can pin markers on the room plan without re-deriving grid
  geometry.
"""

from typing import Any

from app.services.analytics.heatmap.builder import (
    HeatmapBuilder,
    HeatmapKind,
)
from app.services.analytics.heatmap.grid import HeatmapGrid

#: User-facing French labels per heatmap kind.
KIND_LABELS_FR: dict[str, str] = {
    "rf": "Activité RF",
    "anomaly": "Anomalies",
    "movement": "Mouvements",
}


def top_cells(grid: HeatmapGrid, limit: int = 5) -> list[dict[str, Any]]:
    """The ``limit`` hottest non-zero cells with coordinates and intensity."""
    peak = grid.max_value
    ranked = sorted(grid.iter_nonzero(), key=lambda item: item[2], reverse=True)
    cells: list[dict[str, Any]] = []
    for row, col, value in ranked[:limit]:
        x_center, y_center = grid.cell_center(row, col)
        x_min, y_min, x_max, y_max = grid.cell_bounds(row, col)
        cells.append(
            {
                "row": row,
                "col": col,
                "x_m": x_center,
                "y_m": y_center,
                "bounds_m": [x_min, y_min, x_max, y_max],
                "value": value,
                "intensity": value / peak if peak > 0 else 0.0,
            }
        )
    return cells


def scope_summary(
    builder: HeatmapBuilder,
    kind: HeatmapKind,
    scope_id: str,
    day: str | None = None,
    hour: int | None = None,
    band: str | None = None,
    top: int = 5,
) -> dict[str, Any]:
    """One room/center summary: totals, hottest cells, unpositioned count."""
    grid = builder.query(kind, scope_id, day=day, hour=hour, band=band)
    return {
        "kind": kind,
        "label": KIND_LABELS_FR.get(kind, kind),
        "scope_id": scope_id,
        "day": day,
        "hour": hour,
        "band": band,
        "total": grid.total,
        "max": grid.max_value,
        "unpositioned": builder.unpositioned_count(kind, scope_id, day, hour, band),
        "top_cells": top_cells(grid, top),
    }


def rollup_by_day(
    builder: HeatmapBuilder, kind: HeatmapKind, scope_id: str
) -> dict[str, dict[str, float | int]]:
    """day -> {total, unpositioned} across every matching stored key."""
    rollup: dict[str, dict[str, float | int]] = {}
    for key in builder.keys():
        if key.kind != kind or key.day is None:
            continue
        if scope_id != "all" and key.scope_id != scope_id:
            continue
        entry = rollup.setdefault(key.day, {"total": 0.0, "unpositioned": 0})
        entry["total"] += builder.get(key).total
        entry["unpositioned"] += builder.unpositioned_count(
            kind, key.scope_id, key.day, key.hour, key.band
        )
    return rollup


def rollup_by_hour(
    builder: HeatmapBuilder,
    kind: HeatmapKind,
    scope_id: str,
    day: str | None = None,
) -> dict[int, dict[str, float | int]]:
    """hour (0-23) -> {total, unpositioned}, optionally restricted to a day."""
    rollup: dict[int, dict[str, float | int]] = {}
    for key in builder.keys():
        if key.kind != kind or key.hour is None:
            continue
        if scope_id != "all" and key.scope_id != scope_id:
            continue
        if day is not None and key.day != day:
            continue
        entry = rollup.setdefault(key.hour, {"total": 0.0, "unpositioned": 0})
        entry["total"] += builder.get(key).total
        entry["unpositioned"] += builder.unpositioned_count(
            kind, key.scope_id, key.day, key.hour, key.band
        )
    return rollup


def rollup_by_scope(
    builder: HeatmapBuilder, kind: HeatmapKind
) -> dict[str, dict[str, float | int]]:
    """scope_id -> {total, unpositioned} across all days/hours/bands."""
    rollup: dict[str, dict[str, float | int]] = {}
    for key in builder.keys():
        if key.kind != kind:
            continue
        entry = rollup.setdefault(key.scope_id, {"total": 0.0, "unpositioned": 0})
        entry["total"] += builder.get(key).total
    for scope_id, entry in rollup.items():
        entry["unpositioned"] = builder.unpositioned_count(kind, scope_id)
    return rollup
