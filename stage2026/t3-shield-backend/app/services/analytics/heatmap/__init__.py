"""T3-Shield V3 heatmaps (Part 7) — spatial intelligence over rooms.

Turns three event streams into 2D activity grids on the room plan:

  grid.py     — HeatmapGrid: weighted 2D binning, normalization, merge
  builder.py  — HeatmapBuilder: accumulation keyed by
                (kind, scope, day, hour, band) + wildcard queries +
                unpositioned-event counters
  export.py   — JSON / GeoJSON (Polygon per non-zero cell) / PNG
                (pure-stdlib zlib encoder, no PIL/matplotlib)
  summary.py  — rollup dicts (room / day / hour, top hot cells) for the
                future dashboard API

Dependency policy (architecture rule 1): pure Python stdlib + the existing
``Position``/``Severity`` contracts from app.services.anomaly.events. No
Beanie, Redis, FastAPI, app.config or third-party imports — persistence and
publication belong to the future V3 worker/bridge, gated by HEATMAP_ENABLED.
"""

from app.services.analytics.heatmap.builder import (
    BAND_TABLE,
    HeatmapBuilder,
    HeatmapConfig,
    HeatmapKey,
    HeatmapKind,
    SEVERITY_WEIGHTS,
    band_for_frequency,
    rf_weight,
)
from app.services.analytics.heatmap.export import (
    save_geojson,
    save_json,
    save_png,
    to_geojson,
    to_json,
    to_png,
)
from app.services.analytics.heatmap.grid import HeatmapGrid
from app.services.analytics.heatmap.summary import (
    rollup_by_day,
    rollup_by_hour,
    rollup_by_scope,
    scope_summary,
    top_cells,
)

__all__ = [
    "BAND_TABLE",
    "HeatmapBuilder",
    "HeatmapConfig",
    "HeatmapGrid",
    "HeatmapKey",
    "HeatmapKind",
    "SEVERITY_WEIGHTS",
    "band_for_frequency",
    "rf_weight",
    "rollup_by_day",
    "rollup_by_hour",
    "rollup_by_scope",
    "save_geojson",
    "save_json",
    "save_png",
    "scope_summary",
    "to_geojson",
    "to_json",
    "to_png",
    "top_cells",
]
