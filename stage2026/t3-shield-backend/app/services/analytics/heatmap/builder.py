"""HeatmapBuilder — layered accumulation of movement / anomaly / RF activity.

Design decisions:

- **One grid per finest-granularity key.** Every event is stored exactly once
  under ``HeatmapKey(kind, scope_id, day, hour, band)`` with the *actual*
  day / hour / band of the event. Coarser views (per-day, all-days, all-bands,
  whole-site) are produced at read time by ``query()``, which merges every
  matching stored grid. Storing once and merging on read keeps writes O(1)
  and avoids the write-amplification of maintaining every rollup eagerly.
- **``scope_id``** is the org_unit / room identifier the caller attributes
  the event to. Querying with ``scope_id="all"`` merges across every scope.
- **Unpositioned events still count.** Telemetry, anomalies and RF detections
  without a ``Position`` cannot land in a cell, but "3 RF hits in room B
  between 14h and 15h" is valuable on its own — they increment a per-key
  ``unpositioned`` counter surfaced by ``unpositioned_count()`` and by the
  summary module.
- **Severity → weight** (anomalies): low=1, medium=2, high=4, critical=8.
  Doubling per level makes one critical worth eight lows — hot cells are
  driven by gravity, not by volume of low-severity noise.
- **Power → weight** (RF): linearized dBm with a floor at -90 dBm and a
  ceiling at -30 dBm: ``w = clamp((power_dbm + 90) / 60, 0.05, 1.0)``.
  The 0.05 floor guarantees every detection contributes (a hit at -95 dBm is
  still a hit); at/above -30 dBm the weight saturates at 1.0.
- **Frequency → band table** (documented contract, MHz, inclusive bounds):

    ==========  ===================  =========================================
    Band        Range (MHz)          Rationale
    ==========  ===================  =========================================
    GSM900      870 – 960            GSM-R + E-GSM/GSM900 up/downlink
    GSM1800     1710 – 1880          DCS-1800 up/downlink
    3G2100      1920 – 2170          UMTS band 1 up/downlink
    WIFI2G4     2400 – 2500          2.4 GHz ISM (802.11b/g/n)
    BT          (hint only)          Bluetooth shares the 2.4 GHz ISM band and
                                     cannot be told apart by frequency alone —
                                     assigned only via an explicit ``band``
                                     hint (e.g. from ``Detection.band``)
    other       everything else      unknown / unmapped spectrum
    ==========  ===================  =========================================

  ``add_rf`` accepts an optional ``band`` hint which takes precedence over
  the table: the SDR firmware's own classification (``Detection.band``) is
  more trustworthy than a coarse frequency lookup.
- **Pure core.** No Beanie / Redis / FastAPI / app.config imports; the future
  V3 worker feeds this builder and a bridge persists/publishes the exports
  (architecture rule 1).
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from app.services.anomaly.events import Position, Severity
from app.services.analytics.heatmap.grid import HeatmapGrid

HeatmapKind = Literal["rf", "anomaly", "movement"]

KINDS: tuple[HeatmapKind, ...] = ("rf", "anomaly", "movement")

#: Wildcard scope: aggregate across every room / org unit.
SCOPE_ALL: str = "all"

#: Anomaly severity → accumulation weight (doubling per level).
SEVERITY_WEIGHTS: dict[Severity, float] = {
    Severity.LOW: 1.0,
    Severity.MEDIUM: 2.0,
    Severity.HIGH: 4.0,
    Severity.CRITICAL: 8.0,
}

#: RF power linearization bounds (dBm).
POWER_FLOOR_DBM: float = -90.0
POWER_CEILING_DBM: float = -30.0
#: Minimum weight of any RF detection (a hit is never worth zero).
POWER_MIN_WEIGHT: float = 0.05

#: Frequency band table: (band, low_mhz, high_mhz), inclusive, checked in order.
BAND_TABLE: tuple[tuple[str, float, float], ...] = (
    ("GSM900", 870.0, 960.0),
    ("GSM1800", 1710.0, 1880.0),
    ("3G2100", 1920.0, 2170.0),
    ("WIFI2G4", 2400.0, 2500.0),
)

BAND_OTHER: str = "other"
BAND_BT: str = "BT"

#: Normalized spellings accepted as an explicit Bluetooth band hint.
_BT_HINTS: frozenset[str] = frozenset({"bt", "bluetooth", "ble"})


def band_for_frequency(frequency_mhz: float, band_hint: str | None = None) -> str:
    """Map a frequency (MHz) to a band label; an explicit hint wins.

    Bluetooth lives inside the 2.4 GHz ISM range and is only ever assigned
    through ``band_hint`` (see module docstring).
    """
    if band_hint:
        hint = band_hint.strip()
        if hint.lower() in _BT_HINTS:
            return BAND_BT
        if hint:
            return hint
    for band, low, high in BAND_TABLE:
        if low <= frequency_mhz <= high:
            return band
    return BAND_OTHER


def rf_weight(power_dbm: float) -> float:
    """Linearized RF weight in [POWER_MIN_WEIGHT, 1.0] from received power."""
    span = POWER_CEILING_DBM - POWER_FLOOR_DBM
    linear = (power_dbm - POWER_FLOOR_DBM) / span
    return max(POWER_MIN_WEIGHT, min(1.0, linear))


@dataclass(frozen=True)
class HeatmapKey:
    """Identity of one accumulation layer (finest granularity stored).

    day is "YYYY-MM-DD"; hour is 0-23; band is set for kind="rf" only.
    In *queries* day/hour/band may be None, meaning "merge across all".
    """

    kind: HeatmapKind
    scope_id: str
    day: str | None
    hour: int | None
    band: str | None = None


@dataclass
class HeatmapConfig:
    """Builder configuration: default room geometry + per-scope overrides."""

    room_width_m: float = 12.0
    room_height_m: float = 8.0
    cell_m: float = 0.5
    #: Optional per-scope room sizes: scope_id -> (width_m, height_m).
    room_sizes: dict[str, tuple[float, float]] = field(default_factory=dict)

    def size_for(self, scope_id: str) -> tuple[float, float]:
        return self.room_sizes.get(scope_id, (self.room_width_m, self.room_height_m))


class HeatmapBuilder:
    """Accumulates positioned/unpositioned events into per-key HeatmapGrids."""

    def __init__(self, config: HeatmapConfig | None = None) -> None:
        self.config: HeatmapConfig = config or HeatmapConfig()
        self._grids: dict[HeatmapKey, HeatmapGrid] = {}
        self._unpositioned: dict[HeatmapKey, int] = {}

    # ── Ingestion ─────────────────────────────────────────────────────────

    def add_position(self, scope_id: str, position: Position, t: datetime) -> HeatmapKey:
        """Accumulate one presence/movement fix (weight 1.0)."""
        key = self._key("movement", scope_id, t, band=None)
        self._grid_for(key).add(position.x, position.y, 1.0)
        return key

    def add_anomaly(
        self,
        scope_id: str,
        position: Position | None,
        t: datetime,
        severity: Severity,
    ) -> HeatmapKey:
        """Accumulate one anomaly, weighted by severity (see SEVERITY_WEIGHTS)."""
        key = self._key("anomaly", scope_id, t, band=None)
        weight = SEVERITY_WEIGHTS.get(severity, 1.0)
        if position is None:
            self._count_unpositioned(key)
        else:
            self._grid_for(key).add(position.x, position.y, weight)
        return key

    def add_rf(
        self,
        scope_id: str,
        position: Position | None,
        t: datetime,
        frequency_mhz: float,
        power_dbm: float,
        band: str | None = None,
    ) -> HeatmapKey:
        """Accumulate one RF detection, weighted by received power.

        ``band`` is an optional firmware hint (e.g. Detection.band) that
        overrides the frequency table — required to classify Bluetooth.
        """
        resolved_band = band_for_frequency(frequency_mhz, band)
        key = self._key("rf", scope_id, t, band=resolved_band)
        if position is None:
            self._count_unpositioned(key)
        else:
            self._grid_for(key).add(position.x, position.y, rf_weight(power_dbm))
        return key

    # ── Read access ───────────────────────────────────────────────────────

    def get(self, key: HeatmapKey) -> HeatmapGrid:
        """Grid stored under an exact key; empty grid if never written."""
        grid = self._grids.get(key)
        if grid is not None:
            return grid
        width, height = self.config.size_for(key.scope_id)
        return HeatmapGrid(width, height, self.config.cell_m)

    def query(
        self,
        kind: HeatmapKind,
        scope_id: str,
        day: str | None = None,
        hour: int | None = None,
        band: str | None = None,
    ) -> HeatmapGrid:
        """Merged grid across every stored key matching the filters.

        None (or scope_id="all") acts as a wildcard on that dimension.
        """
        width, height = self.config.size_for(scope_id)
        result = HeatmapGrid(width, height, self.config.cell_m)
        for key in self.match_keys(kind, scope_id, day, hour, band):
            result.merge(self._grids[key])
        return result

    def match_keys(
        self,
        kind: HeatmapKind,
        scope_id: str,
        day: str | None = None,
        hour: int | None = None,
        band: str | None = None,
    ) -> list[HeatmapKey]:
        """Stored keys matching the filters (wildcards as in ``query``)."""
        return [
            key
            for key in self._grids
            if self._matches(key, kind, scope_id, day, hour, band)
        ]

    def keys(self) -> list[HeatmapKey]:
        """Every key that received at least one event (positioned or not)."""
        all_keys = set(self._grids) | set(self._unpositioned)
        return sorted(
            all_keys,
            key=lambda k: (k.kind, k.scope_id, k.day or "", -1 if k.hour is None else k.hour, k.band or ""),
        )

    def unpositioned_count(
        self,
        kind: HeatmapKind,
        scope_id: str,
        day: str | None = None,
        hour: int | None = None,
        band: str | None = None,
    ) -> int:
        """Total events without a position across matching keys."""
        return sum(
            count
            for key, count in self._unpositioned.items()
            if self._matches(key, kind, scope_id, day, hour, band)
        )

    # ── Internals ─────────────────────────────────────────────────────────

    @staticmethod
    def _key(kind: HeatmapKind, scope_id: str, t: datetime, band: str | None) -> HeatmapKey:
        return HeatmapKey(
            kind=kind,
            scope_id=scope_id,
            day=t.date().isoformat(),
            hour=t.hour,
            band=band,
        )

    def _grid_for(self, key: HeatmapKey) -> HeatmapGrid:
        grid = self._grids.get(key)
        if grid is None:
            width, height = self.config.size_for(key.scope_id)
            grid = HeatmapGrid(width, height, self.config.cell_m)
            self._grids[key] = grid
        return grid

    def _count_unpositioned(self, key: HeatmapKey) -> None:
        self._unpositioned[key] = self._unpositioned.get(key, 0) + 1

    @staticmethod
    def _matches(
        key: HeatmapKey,
        kind: HeatmapKind,
        scope_id: str,
        day: str | None,
        hour: int | None,
        band: str | None,
    ) -> bool:
        if key.kind != kind:
            return False
        if scope_id != SCOPE_ALL and key.scope_id != scope_id:
            return False
        if day is not None and key.day != day:
            return False
        if hour is not None and key.hour != hour:
            return False
        if band is not None and key.band != band:
            return False
        return True
