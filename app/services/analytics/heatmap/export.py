"""Heatmap exports: JSON (machine), GeoJSON (map overlays), PNG (render).

Design decisions:

- **JSON is the primary machine format.** Full matrix + metadata + max, so a
  dashboard can re-normalize, diff or animate client-side without re-querying.
- **GeoJSON: one Polygon per non-zero cell.** Zero cells are omitted — a
  12x8 m room at 0.5 m is 384 cells and map clients choke on empty polygons.
  Two coordinate modes:

  * With ``origin_lat``/``origin_lng`` (WGS84 position of the room-plan
    origin): cell corners are projected with the small-area equirectangular
    approximation — 1 degree latitude ~ 111 320 m everywhere, 1 degree
    longitude ~ 111 320 x cos(origin_lat) m. Error is millimetric at room
    scale (<100 m), far below cell size; a real projection library would be
    an unjustified dependency.
  * Without an origin, coordinates are the raw room-plan meters and the
    FeatureCollection carries ``"crs": "room-local"`` — a **non-standard
    marker** (RFC 7946 removed crs) telling consumers these are NOT
    lon/lat degrees and must be drawn on the room plan, not a world map.

  Cell properties: ``intensity`` (max-normalized [0,1]) and ``count`` (raw
  accumulated weight).
- **PNG via a hand-written stdlib encoder.** No PIL/matplotlib on the worker
  image (architecture rule). A PNG is a magic signature + chunks, each
  ``len(4) | type(4) | data | crc32(type+data)``: IHDR (8-bit RGB, color
  type 2, no interlace), one IDAT (zlib-compressed scanlines, each prefixed
  with filter byte 0 = None), IEND. Filter 0 costs a few % compression and
  removes all filter logic — right trade for a diagnostic render.
- **Color ramp** (documented contract): piecewise-linear over
  dark blue (13,17,43) -> cyan (0,176,218) -> yellow (250,210,50) ->
  red (220,40,30) at stops 0 / 0.33 / 0.66 / 1.0 of normalized intensity.
  Zero cells use the dark-blue background; non-zero intensities are remapped
  to [0.15, 1.0] so faint cells never fade into the background.
- **Image orientation**: row 0 of the PNG is the TOP of the image and maps
  to the HIGHEST y row of the grid (y axis points up on the room plan).
"""

import json
import math
import struct
import zlib
from typing import Any

from app.services.analytics.heatmap.builder import HeatmapKey
from app.services.analytics.heatmap.grid import HeatmapGrid

#: Meters per degree of latitude (and of longitude at the equator) — WGS84
#: mean; adequate at room scale (see module docstring).
METERS_PER_DEGREE: float = 111_320.0

#: Color ramp stops: (normalized intensity, (r, g, b)).
COLOR_RAMP: tuple[tuple[float, tuple[int, int, int]], ...] = (
    (0.0, (13, 17, 43)),      # dark blue — background / zero
    (0.33, (0, 176, 218)),    # cyan
    (0.66, (250, 210, 50)),   # yellow
    (1.0, (220, 40, 30)),     # red
)

#: Non-zero intensities are remapped into [RAMP_FLOOR, 1.0] for visibility.
RAMP_FLOOR: float = 0.15

_PNG_SIGNATURE: bytes = b"\x89PNG\r\n\x1a\n"


def _key_metadata(key: HeatmapKey) -> dict[str, Any]:
    return {
        "kind": key.kind,
        "scope_id": key.scope_id,
        "day": key.day,
        "hour": key.hour,
        "band": key.band,
    }


# ── JSON ─────────────────────────────────────────────────────────────────────


def to_json(grid: HeatmapGrid, key: HeatmapKey, unpositioned: int = 0) -> dict[str, Any]:
    """Full matrix + metadata dict, ready for json.dumps / an API envelope."""
    return {
        "key": _key_metadata(key),
        "cell_m": grid.cell_m,
        "width_m": grid.width_m,
        "height_m": grid.height_m,
        "rows": grid.rows,
        "cols": grid.cols,
        "total": grid.total,
        "max": grid.max_value,
        "unpositioned": unpositioned,
        "matrix": grid.matrix(),
    }


# ── GeoJSON ──────────────────────────────────────────────────────────────────


def to_geojson(
    grid: HeatmapGrid,
    key: HeatmapKey,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
) -> dict[str, Any]:
    """FeatureCollection with one Polygon per non-zero cell.

    See module docstring for the projection approximation and the
    ``"crs": "room-local"`` marker used when no origin is given.
    """
    geographic = origin_lat is not None and origin_lng is not None
    peak = grid.max_value
    features: list[dict[str, Any]] = []
    for row, col, value in grid.iter_nonzero():
        x_min, y_min, x_max, y_max = grid.cell_bounds(row, col)
        if geographic:
            corners = [
                _project(x_min, y_min, origin_lat, origin_lng),  # type: ignore[arg-type]
                _project(x_max, y_min, origin_lat, origin_lng),  # type: ignore[arg-type]
                _project(x_max, y_max, origin_lat, origin_lng),  # type: ignore[arg-type]
                _project(x_min, y_max, origin_lat, origin_lng),  # type: ignore[arg-type]
            ]
        else:
            corners = [(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)]
        ring = [list(c) for c in corners] + [list(corners[0])]
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {
                    "intensity": value / peak if peak > 0 else 0.0,
                    "count": value,
                    "row": row,
                    "col": col,
                },
            }
        )
    collection: dict[str, Any] = {
        "type": "FeatureCollection",
        "features": features,
        "metadata": _key_metadata(key) | {"cell_m": grid.cell_m, "max": peak},
    }
    if not geographic:
        collection["crs"] = "room-local"
    return collection


def _project(
    x_m: float, y_m: float, origin_lat: float, origin_lng: float
) -> tuple[float, float]:
    """Room-plan meters -> (lng, lat) via equirectangular approximation."""
    lat = origin_lat + y_m / METERS_PER_DEGREE
    lng = origin_lng + x_m / (METERS_PER_DEGREE * math.cos(math.radians(origin_lat)))
    return lng, lat


# ── PNG ──────────────────────────────────────────────────────────────────────


def ramp_color(intensity: float) -> tuple[int, int, int]:
    """Piecewise-linear COLOR_RAMP lookup for a [0,1] intensity."""
    v = max(0.0, min(1.0, intensity))
    for (pos_a, rgb_a), (pos_b, rgb_b) in zip(COLOR_RAMP, COLOR_RAMP[1:]):
        if v <= pos_b:
            span = pos_b - pos_a
            t = 0.0 if span == 0 else (v - pos_a) / span
            return (
                round(rgb_a[0] + (rgb_b[0] - rgb_a[0]) * t),
                round(rgb_a[1] + (rgb_b[1] - rgb_a[1]) * t),
                round(rgb_a[2] + (rgb_b[2] - rgb_a[2]) * t),
            )
    return COLOR_RAMP[-1][1]


def to_png(grid: HeatmapGrid, cell_px: int = 8) -> bytes:
    """Render the grid as a valid RGB PNG (see module docstring for format).

    Image size: (cols*cell_px) x (rows*cell_px). Row 0 (top) = highest y.
    """
    if cell_px <= 0:
        raise ValueError("cell_px must be > 0")
    normalized = grid.normalized()
    width_px = grid.cols * cell_px
    height_px = grid.rows * cell_px

    # Precompute one RGB triple per grid cell.
    background = COLOR_RAMP[0][1]
    colors: list[list[tuple[int, int, int]]] = []
    for row in range(grid.rows):
        row_colors: list[tuple[int, int, int]] = []
        for col in range(grid.cols):
            v = normalized[row][col]
            if v <= 0.0:
                row_colors.append(background)
            else:
                row_colors.append(ramp_color(RAMP_FLOOR + (1.0 - RAMP_FLOOR) * v))
        colors.append(row_colors)

    raw = bytearray()
    for py in range(height_px):
        raw.append(0)  # filter type 0 (None) for every scanline
        grid_row = grid.rows - 1 - (py // cell_px)  # top of image = highest y
        row_colors = colors[grid_row]
        for px in range(width_px):
            raw.extend(row_colors[px // cell_px])

    ihdr = struct.pack(">IIBBBBB", width_px, height_px, 8, 2, 0, 0, 0)
    return (
        _PNG_SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    """One PNG chunk: length, type, data, CRC32 over type+data."""
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


# ── Save helpers ─────────────────────────────────────────────────────────────


def save_json(grid: HeatmapGrid, key: HeatmapKey, path: str, unpositioned: int = 0) -> None:
    """Write to_json output to ``path`` (UTF-8)."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(to_json(grid, key, unpositioned), handle, ensure_ascii=False)


def save_geojson(
    grid: HeatmapGrid,
    key: HeatmapKey,
    path: str,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
) -> None:
    """Write to_geojson output to ``path`` (UTF-8)."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(to_geojson(grid, key, origin_lat, origin_lng), handle, ensure_ascii=False)


def save_png(grid: HeatmapGrid, path: str, cell_px: int = 8) -> None:
    """Write to_png output to ``path`` (binary)."""
    with open(path, "wb") as handle:
        handle.write(to_png(grid, cell_px))
