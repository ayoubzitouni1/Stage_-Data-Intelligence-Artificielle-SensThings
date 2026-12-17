# V3 Part 7 — Heatmaps (`app/services/analytics/heatmap/`)

Spatial intelligence over rooms: turns movement fixes, anomalies and RF
detections into 2D activity grids on the room plan, with JSON / GeoJSON /
PNG exports and rollup summaries for the future dashboard API.

Pure Python stdlib + the existing `Position` / `Severity` contracts from
`app/services/anomaly/events.py`. No Beanie / Redis / FastAPI / numpy / PIL —
persistence and publication belong to the future V3 worker and bridge, gated
by `HEATMAP_ENABLED` (architecture rules 1 and 3).

## Grid model (`grid.py`)

`HeatmapGrid(width_m, height_m, cell_m=0.5)` bins weighted points into square
cells:

- **Convention**: `matrix()[row][col]` — rows index Y (row 0 = y ∈ [0, cell_m)),
  columns index X. Origin = room corner, meters, same as `Position`.
- **Dimensions**: `cols = ceil(width_m / cell_m)`, `rows = ceil(height_m / cell_m)`.
- **Clamping**: `add(x, y, weight)` clamps out-of-bounds coordinates into the
  nearest edge cell instead of dropping them (a fix on the far wall where
  `x == width_m` lands in the last column; sensor noise never loses events).
- **`normalized()`**: max-normalized matrix in [0, 1]; an all-zero grid stays
  all-zero (no division by zero).
- **`cell_bounds(row, col)`** → `(x_min, y_min, x_max, y_max)` meters;
  `cell_center(row, col)` → cell midpoint.
- **`merge(other)`**: element-wise accumulation *in place* (returns self).
  Requires identical `cell_m`; the receiving grid grows to the larger extent,
  so rooms of different sizes aggregate into one site-wide grid.
- `total` (sum of weights), `max_value` (hottest cell), `iter_nonzero()`.

## Keys and bucketing (`builder.py`)

Every event is stored exactly once at the **finest granularity**:

```
HeatmapKey(kind, scope_id, day, hour, band)
```

| Field | Values | Notes |
|---|---|---|
| `kind` | `"rf"` \| `"anomaly"` \| `"movement"` | one layer per stream |
| `scope_id` | org_unit / room id | `"all"` is a **query-time** wildcard |
| `day` | `"YYYY-MM-DD"` | from the event timestamp (`t.date().isoformat()`) |
| `hour` | 0–23 | `t.hour` |
| `band` | band label | RF only; `None` for anomaly/movement |

Coarser views are computed at read time: `query(kind, scope_id, day=None,
hour=None, band=None)` merges every stored grid matching the filters
(`None` = wildcard on that dimension; `scope_id="all"` = every scope).
Storing once + merging on read keeps writes O(1) and avoids eagerly
maintaining every rollup. `get(key)` returns the exact stored grid (or an
empty correctly-sized grid); `keys()` lists every key that received at least
one event, positioned or not.

**Unpositioned events** (no `Position` yet — the localization layer is
flag-gated and firmware positions don't exist today) cannot land in a cell
but still increment a per-key `unpositioned` counter: "3 RF hits in room B
between 14h and 15h" is valuable without coordinates. Read it back with
`unpositioned_count(kind, scope_id, day, hour, band)` (same wildcard rules);
summaries expose it too.

`HeatmapConfig` carries the default room geometry (`room_width_m=12`,
`room_height_m=8`, `cell_m=0.5`) plus optional per-scope overrides
(`room_sizes={"room-a": (20.0, 15.0)}`).

## Weight formulas

**Anomalies** — severity → weight, doubling per level so hot cells are driven
by gravity, not by low-severity volume:

| Severity | Weight |
|---|---|
| low | 1.0 |
| medium | 2.0 |
| high | 4.0 |
| critical | 8.0 |

**RF** — received power is linearized with a floor at −90 dBm and a ceiling
at −30 dBm:

```
w = clamp((power_dbm + 90) / 60, 0.05, 1.0)
```

The 0.05 floor guarantees every detection contributes (a hit at −95 dBm is
still a hit); at/above −30 dBm the weight saturates at 1.0.
Examples: −90 → 0.05, −60 → 0.5, −30 → 1.0.

**Movement** — every position fix weighs 1.0 (pure presence density).

## Frequency band table

`band_for_frequency(frequency_mhz, band_hint=None)` maps `Detection.frequency_mhz`
to a band label (MHz, inclusive bounds, first match wins):

| Band | Range (MHz) | Rationale |
|---|---|---|
| `GSM900` | 870 – 960 | GSM-R + E-GSM/GSM900 up/downlink |
| `GSM1800` | 1710 – 1880 | DCS-1800 up/downlink |
| `3G2100` | 1920 – 2170 | UMTS band 1 up/downlink |
| `WIFI2G4` | 2400 – 2500 | 2.4 GHz ISM (802.11b/g/n) |
| `BT` | *(hint only)* | Bluetooth shares the 2.4 GHz ISM band and cannot be told apart by frequency alone |
| `other` | everything else | unknown / unmapped spectrum |

An explicit `band` hint passed to `add_rf` (e.g. the SDR firmware's own
`Detection.band` classification) **overrides** the table; hints spelled
`bt` / `bluetooth` / `ble` normalize to `BT`. This is the only way an event
is classified as Bluetooth.

## Export formats (`export.py`)

### JSON — `to_json(grid, key, unpositioned=0)`

The machine format: key metadata + `cell_m` / `width_m` / `height_m` /
`rows` / `cols` / `total` / `max` / `unpositioned` + the **full raw matrix**,
so a dashboard can re-normalize, diff or animate client-side.

### GeoJSON — `to_geojson(grid, key, origin_lat=None, origin_lng=None)`

A `FeatureCollection` with **one Polygon per non-zero cell** (zero cells are
omitted), each with properties `{intensity, count, row, col}` where
`intensity` = max-normalized [0, 1] and `count` = raw accumulated weight.

Two coordinate modes:

- **With an origin** (WGS84 position of the room-plan corner): cell corners
  are projected with the small-area equirectangular approximation —
  1° latitude ≈ 111 320 m, 1° longitude ≈ 111 320 × cos(origin_lat) m.
  At room scale (< 100 m) the error is millimetric, far below cell size.
- **Without an origin**: coordinates are the raw room-plan **meters** and the
  collection carries `"crs": "room-local"`. **Caveat**: this is a
  non-standard marker (RFC 7946 removed `crs`); consumers must check it and
  draw those features on the room plan, *never* on a world map — the numbers
  are not degrees.

### PNG — `to_png(grid, cell_px=8)`

A hand-written stdlib encoder (`zlib` + `struct`), no PIL/matplotlib on the
worker image:

- Structure: 8-byte PNG signature, then chunks
  `length(4) | type(4) | data | crc32(type + data)` — `IHDR` (8-bit RGB,
  color type 2, compression 0, filter 0, no interlace), a single `IDAT`
  (zlib-compressed scanlines, **each prefixed with filter byte 0** = None),
  empty `IEND`. Filter 0 costs a few % of compression and removes all filter
  logic — the right trade for a diagnostic render. Decompressed IDAT length
  is exactly `height × (1 + width × 3)`.
- Image size: `(cols × cell_px) × (rows × cell_px)`. **Orientation**: image
  row 0 (top) is the *highest* y grid row — the y axis points up on the room
  plan.
- **Color ramp** (piecewise-linear on max-normalized intensity):
  dark blue `(13,17,43)` → cyan `(0,176,218)` → yellow `(250,210,50)` →
  red `(220,40,30)` at stops 0 / 0.33 / 0.66 / 1.0. Zero cells use the
  dark-blue background; non-zero intensities are remapped into [0.15, 1.0]
  so faint cells never fade into the background.

`save_json` / `save_geojson` / `save_png` write the same outputs to disk.

## Summaries (`summary.py`)

Plain dicts (English keys = machine contract, `label` = French user-facing
string, per the V1/V2 convention) ready for the future heatmaps router:

- `scope_summary(builder, kind, scope_id, ...)` — total, max, unpositioned
  count and the top-N hottest cells **with coordinates** (center + bounds in
  meters) so the frontend can pin markers without re-deriving grid geometry.
- `rollup_by_day(builder, kind, scope_id)` — `day → {total, unpositioned}`.
- `rollup_by_hour(builder, kind, scope_id, day=None)` — `hour → {total, unpositioned}`.
- `rollup_by_scope(builder, kind)` — `scope_id → {total, unpositioned}`.

## Tests

`tests/test_heatmap.py` — 36 tests, no infrastructure: binning/edge/clamping,
normalization, merge (incl. growth and cell-size mismatch), band table and
hint precedence, severity/power weighting, day/hour/band bucketing, wildcard
query merging, unpositioned counting, GeoJSON validity (closed rings, one
feature per non-zero cell, intensity/count, `room-local` marker), PNG
validity (magic, IHDR/IDAT/IEND, CRC-consistent IEND, IDAT decompressed
length, filter bytes, ramp vs background pixels), summaries and rollups.
