"""HeatmapGrid — 2D spatial binning of weighted events in room-plan meters.

Design decisions:

- **Row/column convention.** ``matrix()[row][col]``: rows index the Y axis
  (row 0 = y in [0, cell_m)), columns index the X axis. This matches the
  room-plan convention of ``Position`` (origin = room corner, meters) used
  by the anomaly engine and the localization layer.
- **Clamping, not dropping.** Positions slightly outside the declared room
  (sensor noise, positions on the far wall where ``x == width_m``) are
  clamped into the nearest edge cell instead of being discarded — a heatmap
  that silently drops fixes lies about activity levels.
- **Weights, not just counts.** ``add(x, y, weight)`` accumulates floats so
  the same grid type serves raw presence counts (weight=1), severity-scaled
  anomalies and power-scaled RF hits.
- **Growable merge.** ``merge(other)`` accumulates in place and grows the
  receiving grid when the other grid is larger (same ``cell_m`` required).
  This lets the builder aggregate rooms of different sizes into one grid
  without a separate "resize" API.
- **Pure stdlib, pure state.** No numpy: grids are a few thousand cells at
  0.5 m resolution, plain lists are fast enough and keep the worker image
  dependency-free (architecture rule: heatmap core imports nothing heavy).
"""

import math
from typing import Iterator


class HeatmapGrid:
    """Accumulates weighted 2D points into a regular grid of square cells."""

    def __init__(self, width_m: float, height_m: float, cell_m: float = 0.5) -> None:
        if width_m <= 0 or height_m <= 0:
            raise ValueError("width_m and height_m must be > 0")
        if cell_m <= 0:
            raise ValueError("cell_m must be > 0")
        self.width_m: float = float(width_m)
        self.height_m: float = float(height_m)
        self.cell_m: float = float(cell_m)
        self.cols: int = max(1, math.ceil(width_m / cell_m))
        self.rows: int = max(1, math.ceil(height_m / cell_m))
        self._cells: list[list[float]] = [
            [0.0] * self.cols for _ in range(self.rows)
        ]

    # ── Accumulation ──────────────────────────────────────────────────────

    def add(self, x: float, y: float, weight: float = 1.0) -> tuple[int, int]:
        """Add ``weight`` at position (x, y) meters; returns (row, col) hit.

        Out-of-bounds coordinates are clamped to the nearest edge cell.
        """
        col = self._clamp_index(int(x // self.cell_m), self.cols)
        row = self._clamp_index(int(y // self.cell_m), self.rows)
        self._cells[row][col] += weight
        return row, col

    @staticmethod
    def _clamp_index(index: int, size: int) -> int:
        return max(0, min(index, size - 1))

    def merge(self, other: "HeatmapGrid") -> "HeatmapGrid":
        """Accumulate ``other`` into this grid (in place); returns self.

        Requires identical ``cell_m``; the receiving grid grows to cover the
        larger of the two extents so rooms of different sizes can aggregate.
        """
        if other.cell_m != self.cell_m:
            raise ValueError(
                f"cell size mismatch: {self.cell_m} != {other.cell_m}"
            )
        self._grow(other.rows, other.cols, other.width_m, other.height_m)
        for row in range(other.rows):
            src = other._cells[row]
            dst = self._cells[row]
            for col in range(other.cols):
                if src[col]:
                    dst[col] += src[col]
        return self

    def _grow(self, rows: int, cols: int, width_m: float, height_m: float) -> None:
        if cols > self.cols:
            pad = cols - self.cols
            for row_cells in self._cells:
                row_cells.extend([0.0] * pad)
            self.cols = cols
            self.width_m = max(self.width_m, width_m)
        if rows > self.rows:
            for _ in range(rows - self.rows):
                self._cells.append([0.0] * self.cols)
            self.rows = rows
            self.height_m = max(self.height_m, height_m)

    # ── Read access ───────────────────────────────────────────────────────

    def matrix(self) -> list[list[float]]:
        """Raw accumulated values as a rows x cols list of lists (copy)."""
        return [row[:] for row in self._cells]

    def normalized(self) -> list[list[float]]:
        """Max-normalized matrix in [0, 1]; all-zero grid stays all-zero."""
        peak = self.max_value
        if peak <= 0:
            return [[0.0] * self.cols for _ in range(self.rows)]
        return [[value / peak for value in row] for row in self._cells]

    def cell_bounds(self, row: int, col: int) -> tuple[float, float, float, float]:
        """(x_min, y_min, x_max, y_max) in meters of cell (row, col)."""
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise IndexError(f"cell ({row}, {col}) outside {self.rows}x{self.cols} grid")
        x_min = col * self.cell_m
        y_min = row * self.cell_m
        return x_min, y_min, x_min + self.cell_m, y_min + self.cell_m

    def cell_center(self, row: int, col: int) -> tuple[float, float]:
        """(x, y) meters of the center of cell (row, col)."""
        x_min, y_min, x_max, y_max = self.cell_bounds(row, col)
        return (x_min + x_max) / 2.0, (y_min + y_max) / 2.0

    def iter_nonzero(self) -> Iterator[tuple[int, int, float]]:
        """Yield (row, col, value) for every cell with value > 0."""
        for row in range(self.rows):
            row_cells = self._cells[row]
            for col in range(self.cols):
                if row_cells[col] > 0:
                    yield row, col, row_cells[col]

    @property
    def total(self) -> float:
        """Sum of all accumulated weights."""
        return sum(sum(row) for row in self._cells)

    @property
    def max_value(self) -> float:
        """Largest single-cell value (0.0 for an empty grid)."""
        return max((max(row) for row in self._cells), default=0.0)

    def __repr__(self) -> str:  # pragma: no cover - debug convenience
        return (
            f"HeatmapGrid({self.width_m}x{self.height_m} m, cell={self.cell_m} m, "
            f"{self.rows}x{self.cols} cells, total={self.total:.2f})"
        )
