"""Tests for the V3 heatmap package — pure core, no infrastructure."""

import zlib
from datetime import datetime, timezone

import pytest

from app.services.anomaly.events import Position, Severity
from app.services.analytics.heatmap.builder import (
    HeatmapBuilder,
    HeatmapConfig,
    HeatmapKey,
    band_for_frequency,
    rf_weight,
)
from app.services.analytics.heatmap.export import to_geojson, to_json, to_png
from app.services.analytics.heatmap.grid import HeatmapGrid
from app.services.analytics.heatmap.summary import (
    rollup_by_day,
    rollup_by_hour,
    scope_summary,
)


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, day, hour, minute, tzinfo=timezone.utc)


# ── HeatmapGrid ──────────────────────────────────────────────────────────────


class TestGrid:
    def test_binning_lands_in_right_cell(self):
        grid = HeatmapGrid(10.0, 8.0, cell_m=0.5)
        row, col = grid.add(1.25, 3.75)
        assert (row, col) == (7, 2)
        assert grid.matrix()[7][2] == 1.0

    def test_cell_edge_belongs_to_upper_cell(self):
        grid = HeatmapGrid(10.0, 8.0, cell_m=0.5)
        row, col = grid.add(0.5, 0.0)  # exactly on the boundary between col 0 and 1
        assert (row, col) == (0, 1)

    def test_out_of_bounds_clamped(self):
        grid = HeatmapGrid(10.0, 8.0, cell_m=0.5)
        assert grid.add(-3.0, -1.0) == (0, 0)
        assert grid.add(10.0, 8.0) == (grid.rows - 1, grid.cols - 1)  # far walls
        assert grid.add(99.0, 99.0) == (grid.rows - 1, grid.cols - 1)
        assert grid.total == 3.0

    def test_dimensions(self):
        grid = HeatmapGrid(10.0, 8.0, cell_m=0.5)
        assert (grid.rows, grid.cols) == (16, 20)
        # non-integer ratio rounds up
        assert HeatmapGrid(1.1, 1.0, cell_m=0.5).cols == 3

    def test_weights_and_totals(self):
        grid = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        grid.add(0.5, 0.5, weight=2.0)
        grid.add(0.5, 0.5, weight=3.0)
        grid.add(3.5, 3.5, weight=1.0)
        assert grid.total == 6.0
        assert grid.max_value == 5.0

    def test_normalized(self):
        grid = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        grid.add(0.5, 0.5, weight=4.0)
        grid.add(2.5, 2.5, weight=1.0)
        norm = grid.normalized()
        assert norm[0][0] == 1.0
        assert norm[2][2] == 0.25
        assert norm[3][3] == 0.0

    def test_normalized_zero_safe(self):
        grid = HeatmapGrid(2.0, 2.0, cell_m=1.0)
        assert grid.normalized() == [[0.0, 0.0], [0.0, 0.0]]
        assert grid.max_value == 0.0

    def test_cell_bounds_and_center(self):
        grid = HeatmapGrid(10.0, 8.0, cell_m=0.5)
        assert grid.cell_bounds(0, 0) == (0.0, 0.0, 0.5, 0.5)
        assert grid.cell_bounds(7, 2) == (1.0, 3.5, 1.5, 4.0)
        assert grid.cell_center(0, 0) == (0.25, 0.25)
        with pytest.raises(IndexError):
            grid.cell_bounds(16, 0)

    def test_merge_same_size(self):
        a = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        b = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        a.add(0.5, 0.5, 1.0)
        b.add(0.5, 0.5, 2.0)
        b.add(3.5, 0.5, 5.0)
        result = a.merge(b)
        assert result is a
        assert a.matrix()[0][0] == 3.0
        assert a.matrix()[0][3] == 5.0
        assert a.total == 8.0

    def test_merge_grows_receiver(self):
        small = HeatmapGrid(2.0, 2.0, cell_m=1.0)
        big = HeatmapGrid(4.0, 3.0, cell_m=1.0)
        big.add(3.5, 2.5, 7.0)
        small.merge(big)
        assert (small.rows, small.cols) == (3, 4)
        assert small.matrix()[2][3] == 7.0

    def test_merge_cell_size_mismatch_raises(self):
        with pytest.raises(ValueError):
            HeatmapGrid(4.0, 4.0, cell_m=1.0).merge(HeatmapGrid(4.0, 4.0, cell_m=0.5))


# ── Band table and weights ───────────────────────────────────────────────────


class TestWeights:
    def test_band_table(self):
        assert band_for_frequency(942.0) == "GSM900"
        assert band_for_frequency(1805.0) == "GSM1800"
        assert band_for_frequency(2140.0) == "3G2100"
        assert band_for_frequency(2437.0) == "WIFI2G4"
        assert band_for_frequency(433.0) == "other"
        assert band_for_frequency(5800.0) == "other"

    def test_band_hint_wins(self):
        assert band_for_frequency(2440.0, band_hint="bluetooth") == "BT"
        assert band_for_frequency(2440.0, band_hint="BT") == "BT"
        assert band_for_frequency(700.0, band_hint="LTE700") == "LTE700"

    def test_rf_weight_linearization(self):
        assert rf_weight(-90.0) == pytest.approx(0.05)   # floor -> min weight
        assert rf_weight(-120.0) == pytest.approx(0.05)  # below floor clamped
        assert rf_weight(-60.0) == pytest.approx(0.5)
        assert rf_weight(-30.0) == pytest.approx(1.0)    # ceiling
        assert rf_weight(0.0) == pytest.approx(1.0)      # above ceiling clamped


# ── HeatmapBuilder ───────────────────────────────────────────────────────────


class TestBuilder:
    def make_builder(self) -> HeatmapBuilder:
        return HeatmapBuilder(HeatmapConfig(room_width_m=10.0, room_height_m=8.0, cell_m=0.5))

    def test_position_key_bucketing(self):
        builder = self.make_builder()
        key = builder.add_position("room-a", Position(x=1.0, y=1.0), ts(5, 14))
        assert key == HeatmapKey("movement", "room-a", "2026-08-05", 14, None)
        assert builder.get(key).total == 1.0

    def test_day_hour_band_bucketing(self):
        builder = self.make_builder()
        pos = Position(x=1.0, y=1.0)
        builder.add_rf("room-a", pos, ts(5, 14), 942.0, -60.0)
        builder.add_rf("room-a", pos, ts(5, 15), 942.0, -60.0)   # other hour
        builder.add_rf("room-a", pos, ts(6, 14), 942.0, -60.0)   # other day
        builder.add_rf("room-a", pos, ts(5, 14), 2437.0, -60.0)  # other band
        assert len(builder.keys()) == 4
        assert builder.get(HeatmapKey("rf", "room-a", "2026-08-05", 14, "GSM900")).total == pytest.approx(0.5)

    def test_severity_weighting(self):
        builder = self.make_builder()
        pos = Position(x=2.0, y=2.0)
        t = ts(5, 10)
        builder.add_anomaly("room-a", pos, t, Severity.LOW)
        builder.add_anomaly("room-a", pos, t, Severity.MEDIUM)
        builder.add_anomaly("room-a", pos, t, Severity.HIGH)
        builder.add_anomaly("room-a", pos, t, Severity.CRITICAL)
        grid = builder.get(HeatmapKey("anomaly", "room-a", "2026-08-05", 10, None))
        assert grid.total == pytest.approx(1.0 + 2.0 + 4.0 + 8.0)

    def test_power_weighting(self):
        builder = self.make_builder()
        builder.add_rf("room-a", Position(x=1.0, y=1.0), ts(5, 9), 942.0, -30.0)
        builder.add_rf("room-a", Position(x=1.0, y=1.0), ts(5, 9), 942.0, -90.0)
        grid = builder.query("rf", "room-a")
        assert grid.total == pytest.approx(1.0 + 0.05)

    def test_query_merges_across_hours(self):
        builder = self.make_builder()
        pos = Position(x=1.0, y=1.0)
        for hour in (8, 9, 10):
            builder.add_position("room-a", pos, ts(5, hour))
        day_grid = builder.query("movement", "room-a", day="2026-08-05")
        assert day_grid.total == 3.0
        hour_grid = builder.query("movement", "room-a", day="2026-08-05", hour=9)
        assert hour_grid.total == 1.0

    def test_query_scope_all_merges_rooms(self):
        builder = self.make_builder()
        builder.add_position("room-a", Position(x=1.0, y=1.0), ts(5, 8))
        builder.add_position("room-b", Position(x=1.0, y=1.0), ts(5, 8))
        assert builder.query("movement", "all").total == 2.0
        assert builder.query("movement", "room-a").total == 1.0

    def test_query_band_filter(self):
        builder = self.make_builder()
        pos = Position(x=1.0, y=1.0)
        builder.add_rf("room-a", pos, ts(5, 8), 942.0, -30.0)
        builder.add_rf("room-a", pos, ts(5, 8), 2437.0, -30.0)
        assert builder.query("rf", "room-a", band="GSM900").total == pytest.approx(1.0)
        assert builder.query("rf", "room-a").total == pytest.approx(2.0)

    def test_unpositioned_counting(self):
        builder = self.make_builder()
        t = ts(5, 14)
        builder.add_anomaly("room-a", None, t, Severity.HIGH)
        builder.add_rf("room-a", None, t, 942.0, -50.0)
        builder.add_rf("room-a", None, ts(5, 15), 942.0, -50.0)
        assert builder.unpositioned_count("anomaly", "room-a") == 1
        assert builder.unpositioned_count("rf", "room-a") == 2
        assert builder.unpositioned_count("rf", "room-a", hour=14) == 1
        # unpositioned events add nothing to the grids
        assert builder.query("rf", "room-a").total == 0.0
        # but their keys are listed
        assert HeatmapKey("rf", "room-a", "2026-08-05", 14, "GSM900") in builder.keys()

    def test_get_unknown_key_returns_empty_grid(self):
        builder = self.make_builder()
        grid = builder.get(HeatmapKey("movement", "nowhere", "2026-01-01", 0, None))
        assert grid.total == 0.0
        assert (grid.rows, grid.cols) == (16, 20)

    def test_per_scope_room_size(self):
        config = HeatmapConfig(room_width_m=10.0, room_height_m=8.0, cell_m=0.5,
                               room_sizes={"big": (20.0, 20.0)})
        builder = HeatmapBuilder(config)
        key = builder.add_position("big", Position(x=19.0, y=19.0), ts(5, 8))
        grid = builder.get(key)
        assert (grid.rows, grid.cols) == (40, 40)
        assert grid.matrix()[38][38] == 1.0


# ── GeoJSON export ───────────────────────────────────────────────────────────


class TestGeoJSON:
    def make_grid(self) -> tuple[HeatmapGrid, HeatmapKey]:
        grid = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        grid.add(0.5, 0.5, 4.0)
        grid.add(2.5, 1.5, 1.0)
        key = HeatmapKey("movement", "room-a", "2026-08-05", 14, None)
        return grid, key

    def test_valid_feature_collection(self):
        grid, key = self.make_grid()
        geojson = to_geojson(grid, key)
        assert geojson["type"] == "FeatureCollection"
        assert len(geojson["features"]) == 2  # one per non-zero cell
        for feature in geojson["features"]:
            assert feature["type"] == "Feature"
            geometry = feature["geometry"]
            assert geometry["type"] == "Polygon"
            ring = geometry["coordinates"][0]
            assert len(ring) == 5 and ring[0] == ring[-1]  # closed ring

    def test_room_local_crs_marker(self):
        grid, key = self.make_grid()
        assert to_geojson(grid, key)["crs"] == "room-local"
        assert "crs" not in to_geojson(grid, key, origin_lat=48.85, origin_lng=2.35)

    def test_intensity_and_count(self):
        grid, key = self.make_grid()
        by_cell = {
            (f["properties"]["row"], f["properties"]["col"]): f["properties"]
            for f in to_geojson(grid, key)["features"]
        }
        assert by_cell[(0, 0)]["count"] == 4.0
        assert by_cell[(0, 0)]["intensity"] == 1.0
        assert by_cell[(1, 2)]["count"] == 1.0
        assert by_cell[(1, 2)]["intensity"] == 0.25

    def test_room_local_coordinates_are_meters(self):
        grid, key = self.make_grid()
        feature = next(
            f for f in to_geojson(grid, key)["features"]
            if (f["properties"]["row"], f["properties"]["col"]) == (1, 2)
        )
        ring = feature["geometry"]["coordinates"][0]
        assert ring[0] == [2.0, 1.0]
        assert ring[2] == [3.0, 2.0]

    def test_json_export(self):
        grid, key = self.make_grid()
        payload = to_json(grid, key, unpositioned=3)
        assert payload["rows"] == 4 and payload["cols"] == 4
        assert payload["max"] == 4.0
        assert payload["total"] == 5.0
        assert payload["unpositioned"] == 3
        assert payload["matrix"][0][0] == 4.0
        assert payload["key"]["kind"] == "movement"
        assert payload["cell_m"] == 1.0


# ── PNG export ───────────────────────────────────────────────────────────────


class TestPNG:
    def make_grid(self) -> HeatmapGrid:
        grid = HeatmapGrid(4.0, 4.0, cell_m=1.0)
        grid.add(0.5, 0.5, 4.0)
        grid.add(2.5, 2.5, 1.0)
        return grid

    def test_png_magic_and_chunks(self):
        png = to_png(self.make_grid(), cell_px=2)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert b"IHDR" in png
        assert b"IDAT" in png
        assert png.endswith(b"IEND" + zlib.crc32(b"IEND").to_bytes(4, "big"))

    def test_idat_decompresses_to_expected_length(self):
        cell_px = 3
        grid = self.make_grid()
        png = to_png(grid, cell_px=cell_px)
        idat_start = png.index(b"IDAT")
        length = int.from_bytes(png[idat_start - 4 : idat_start], "big")
        raw = zlib.decompress(png[idat_start + 4 : idat_start + 4 + length])
        w = grid.cols * cell_px
        h = grid.rows * cell_px
        assert len(raw) == h * (1 + w * 3)  # filter byte + RGB per row
        # every scanline uses filter type 0
        stride = 1 + w * 3
        assert all(raw[i] == 0 for i in range(0, len(raw), stride))

    def test_nonzero_cells_colored_zero_cells_background(self):
        cell_px = 2
        grid = self.make_grid()
        png = to_png(grid, cell_px=cell_px)
        idat_start = png.index(b"IDAT")
        length = int.from_bytes(png[idat_start - 4 : idat_start], "big")
        raw = zlib.decompress(png[idat_start + 4 : idat_start + 4 + length])
        w = grid.cols * cell_px
        stride = 1 + w * 3

        def pixel(image_row: int, image_col: int) -> tuple[int, int, int]:
            offset = image_row * stride + 1 + image_col * 3
            return raw[offset], raw[offset + 1], raw[offset + 2]

        background = (13, 17, 43)
        # grid row 0 (max cell) is at the BOTTOM of the image (y axis up)
        bottom = grid.rows * cell_px - 1
        assert pixel(bottom, 0) != background          # hot cell (0,0), red end
        assert pixel(bottom, w - 1) == background      # empty cell (0,3)
        # grid cell (2,2) with normalized 0.25 must still be visibly non-background
        row_2_2 = (grid.rows - 1 - 2) * cell_px
        assert pixel(row_2_2, 2 * cell_px) != background

    def test_ihdr_dimensions(self):
        import struct

        grid = self.make_grid()
        png = to_png(grid, cell_px=8)
        ihdr_start = png.index(b"IHDR") + 4
        width, height, depth, color_type = struct.unpack(">IIBB", png[ihdr_start : ihdr_start + 10])
        assert (width, height) == (32, 32)
        assert depth == 8 and color_type == 2  # 8-bit RGB


# ── Summaries ────────────────────────────────────────────────────────────────


class TestSummary:
    def make_builder(self) -> HeatmapBuilder:
        builder = HeatmapBuilder(HeatmapConfig(room_width_m=4.0, room_height_m=4.0, cell_m=1.0))
        builder.add_anomaly("room-a", Position(x=0.5, y=0.5), ts(5, 9), Severity.CRITICAL)
        builder.add_anomaly("room-a", Position(x=2.5, y=2.5), ts(5, 10), Severity.LOW)
        builder.add_anomaly("room-a", None, ts(5, 10), Severity.LOW)
        builder.add_anomaly("room-a", Position(x=0.5, y=0.5), ts(6, 9), Severity.MEDIUM)
        return builder

    def test_scope_summary(self):
        summary = scope_summary(self.make_builder(), "anomaly", "room-a")
        assert summary["label"] == "Anomalies"
        assert summary["total"] == pytest.approx(8.0 + 1.0 + 2.0)
        assert summary["unpositioned"] == 1
        top = summary["top_cells"]
        assert top[0]["row"] == 0 and top[0]["col"] == 0
        assert top[0]["value"] == pytest.approx(10.0)  # 8 (critical) + 2 (medium)
        assert top[0]["intensity"] == 1.0
        assert top[0]["x_m"] == 0.5 and top[0]["y_m"] == 0.5

    def test_rollup_by_day(self):
        rollup = rollup_by_day(self.make_builder(), "anomaly", "room-a")
        assert rollup["2026-08-05"]["total"] == pytest.approx(9.0)
        assert rollup["2026-08-05"]["unpositioned"] == 1
        assert rollup["2026-08-06"]["total"] == pytest.approx(2.0)
        assert rollup["2026-08-06"]["unpositioned"] == 0

    def test_rollup_by_hour(self):
        rollup = rollup_by_hour(self.make_builder(), "anomaly", "room-a", day="2026-08-05")
        assert rollup[9]["total"] == pytest.approx(8.0)
        assert rollup[10]["total"] == pytest.approx(1.0)
        assert rollup[10]["unpositioned"] == 1
