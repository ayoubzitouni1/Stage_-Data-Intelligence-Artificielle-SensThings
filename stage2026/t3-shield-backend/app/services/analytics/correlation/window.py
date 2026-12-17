"""Sliding time window over AnomalyEvent streams.

Design decisions:
  * Sorted insertion (bisect), not append: the worker may deliver anomalies
    out of order (sweep rules detect late, batches interleave devices), and
    every downstream detector assumes time-ordered evidence.
  * Deduplication by anomaly id at the window boundary: re-feeding the same
    batch is a no-op, which makes the whole engine idempotent for free.
  * Per-device buffers + on-demand global/org views: sequence and cascade
    detection are per-device hot paths; org-level grouping happens once per
    feed and can afford a merge.
"""

import bisect
from datetime import datetime, timedelta

from app.services.anomaly.events import AnomalyEvent

from app.services.analytics.correlation.models import event_time


class SlidingEventWindow:
    """Time-ordered buffer of anomalies, per device, bounded by window_s."""

    def __init__(self, window_s: float = 600.0):
        self.window_s = window_s
        self._by_device: dict[str, list[AnomalyEvent]] = {}
        self._ids: set[str] = set()

    # ── Feeding ──

    def add(self, anomaly: AnomalyEvent) -> bool:
        """Insert one anomaly in time order. Returns False on duplicate id."""
        if anomaly.id in self._ids:
            return False
        self._ids.add(anomaly.id)
        buf = self._by_device.setdefault(anomaly.device_id, [])
        # Tie-break on id so ordering is deterministic for equal timestamps.
        bisect.insort(buf, anomaly, key=lambda a: (event_time(a), a.id))
        return True

    def prune(self, now: datetime) -> None:
        """Drop anomalies older than now - window_s (evidence horizon)."""
        cutoff = now - timedelta(seconds=self.window_s)
        for device_id in list(self._by_device):
            buf = self._by_device[device_id]
            kept = [a for a in buf if event_time(a) >= cutoff]
            if kept:
                self._by_device[device_id] = kept
            else:
                del self._by_device[device_id]
            for a in buf:
                if event_time(a) < cutoff:
                    self._ids.discard(a.id)

    # ── Views ──

    def device_events(self, device_id: str) -> list[AnomalyEvent]:
        """Time-ordered anomalies of one device (copy)."""
        return list(self._by_device.get(device_id, []))

    def device_ids(self) -> list[str]:
        return sorted(self._by_device.keys())

    def all_events(self) -> list[AnomalyEvent]:
        """All buffered anomalies, globally time-ordered."""
        merged: list[AnomalyEvent] = [a for buf in self._by_device.values() for a in buf]
        merged.sort(key=lambda a: (event_time(a), a.id))
        return merged

    def events_by_org_unit(self) -> dict[str | None, list[AnomalyEvent]]:
        """Time-ordered anomalies grouped by org_unit_id.

        Devices without an org_unit are grouped under None so deployments
        that don't use org units still get collaborative detection.
        """
        groups: dict[str | None, list[AnomalyEvent]] = {}
        for a in self.all_events():
            groups.setdefault(a.org_unit_id, []).append(a)
        return groups

    def __len__(self) -> int:
        return len(self._ids)
