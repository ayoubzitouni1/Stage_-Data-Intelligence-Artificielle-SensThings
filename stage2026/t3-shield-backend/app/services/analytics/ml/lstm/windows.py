"""Sliding windows + min-max normalisation over FeatureVector streams.

Design decisions:
  - A window is a plain ``list[list[float]]`` (window_size rows × len(FEATURE_NAMES)
    columns). Keeping windows as pure-Python lists means this module has ZERO
    numpy dependency: the model converts to arrays at its own boundary, and
    the whole package imports on a bare Python install (lazy-heavy-deps rule).
  - MinMax (not StandardScaler) normalisation: LSTM gates saturate outside
    roughly [-3, 3]; mapping every feature to [0, 1] keeps sigmoid/tanh in
    their useful range and makes the reconstruction MSE comparable across
    features regardless of native scale (battery 0-100 vs speed 0-5).
  - The normalizer is fitted on TRAINING windows only and its state
    (mins/maxs per feature) is persisted with the model — scoring always
    normalises with the training statistics, never with the incoming data
    (that would hide exactly the anomalies we look for).
  - Constant features (e.g. ``healthy`` = 1.0 on a clean campus) get a unit
    range instead of dividing by zero: they normalise to 0.0 and any runtime
    deviation shows up as a clean non-zero residual.
"""

from collections.abc import Sequence

from app.services.analytics.features import FEATURE_NAMES, FeatureVector

# One feature row (FEATURE_NAMES order) / one window of consecutive rows.
Row = list[float]
Window = list[Row]

_EPS = 1e-12


def _coerce_row(row: FeatureVector | Sequence[float]) -> Row:
    """FeatureVector → FEATURE_NAMES-ordered floats; raw sequences pass through."""
    if isinstance(row, FeatureVector):
        return row.as_list()
    return [float(v) for v in row]


class WindowGenerator:
    """Stream of feature rows → overlapping fixed-length windows.

    Accepts FeatureVector instances or raw ``list[float]`` rows already in
    FEATURE_NAMES order. Rows are assumed contiguous in time for ONE device —
    callers (dataset builder, detector rule) are responsible for never mixing
    devices or bridging gaps across excluded rows.
    """

    def __init__(self, window_size: int, stride: int = 1):
        if window_size < 2:
            raise ValueError(f"window_size doit être >= 2 (reçu {window_size})")
        if stride < 1:
            raise ValueError(f"stride doit être >= 1 (reçu {stride})")
        self.window_size = window_size
        self.stride = stride

    def generate(self, rows: Sequence[FeatureVector | Sequence[float]]) -> list[Window]:
        """All full windows: starts at 0, stride, 2·stride, … while they fit."""
        coerced = [_coerce_row(r) for r in rows]
        out: list[Window] = []
        start = 0
        while start + self.window_size <= len(coerced):
            out.append([list(r) for r in coerced[start:start + self.window_size]])
            start += self.stride
        return out


class MinMaxNormalizer:
    """Per-feature min-max scaler with persistable state.

    fit() learns mins/maxs over every row of the training windows;
    transform() maps each feature to (v - min) / (max - min). Values outside
    the training range intentionally land outside [0, 1] — an out-of-envelope
    input SHOULD look extreme to the autoencoder.
    """

    def __init__(self) -> None:
        self.mins: list[float] | None = None
        self.maxs: list[float] | None = None

    @property
    def fitted(self) -> bool:
        return self.mins is not None and self.maxs is not None

    def fit(self, windows: Sequence[Window]) -> "MinMaxNormalizer":
        rows = [row for w in windows for row in w]
        if not rows:
            raise ValueError("MinMaxNormalizer: aucune donnée d'entraînement")
        n = len(rows[0])
        mins = list(rows[0])
        maxs = list(rows[0])
        for row in rows[1:]:
            if len(row) != n:
                raise ValueError(
                    f"MinMaxNormalizer: largeur de ligne incohérente ({len(row)} != {n})"
                )
            for j, v in enumerate(row):
                if v < mins[j]:
                    mins[j] = v
                if v > maxs[j]:
                    maxs[j] = v
        self.mins = mins
        self.maxs = maxs
        return self

    def _ranges(self) -> list[float]:
        assert self.mins is not None and self.maxs is not None
        # Constant feature → unit range: normalised value 0.0, no div-by-zero.
        return [(hi - lo) if (hi - lo) > _EPS else 1.0
                for lo, hi in zip(self.mins, self.maxs)]

    def transform(self, window: Window) -> Window:
        if not self.fitted:
            raise RuntimeError("MinMaxNormalizer: fit() requis avant transform()")
        assert self.mins is not None
        ranges = self._ranges()
        return [[(v - lo) / rg for v, lo, rg in zip(row, self.mins, ranges)]
                for row in window]

    def inverse_transform(self, window: Window) -> Window:
        if not self.fitted:
            raise RuntimeError("MinMaxNormalizer: fit() requis avant inverse_transform()")
        assert self.mins is not None
        ranges = self._ranges()
        return [[v * rg + lo for v, lo, rg in zip(row, self.mins, ranges)]
                for row in window]

    # ── Persistable state ──

    def get_state(self) -> dict[str, list[float]]:
        if not self.fitted:
            raise RuntimeError("MinMaxNormalizer: fit() requis avant get_state()")
        assert self.mins is not None and self.maxs is not None
        return {"mins": list(self.mins), "maxs": list(self.maxs)}

    @classmethod
    def from_state(cls, state: dict[str, list[float]]) -> "MinMaxNormalizer":
        norm = cls()
        norm.mins = [float(v) for v in state["mins"]]
        norm.maxs = [float(v) for v in state["maxs"]]
        return norm


__all__ = ["FEATURE_NAMES", "MinMaxNormalizer", "Row", "Window", "WindowGenerator"]
