"""Snapshot persistence port + in-memory implementation.

The Mongo implementation lives in the V3 bridge (app/services/
localization_bridge.py) — this module stays import-clean of Beanie.
"""

from typing import Protocol, runtime_checkable

from app.services.analytics.digital_twin.models import TwinSnapshot


@runtime_checkable
class SnapshotStore(Protocol):
    async def save(self, snapshot: TwinSnapshot) -> None: ...

    async def list_snapshots(self, room_id: str, limit: int = 50) -> list[TwinSnapshot]: ...

    async def get(self, room_id: str, seq: int) -> TwinSnapshot | None: ...


class InMemorySnapshotStore:
    """Test/demo implementation — newest first, bounded per room."""

    def __init__(self, max_per_room: int = 500):
        self.max_per_room = max_per_room
        self._by_room: dict[str, list[TwinSnapshot]] = {}

    async def save(self, snapshot: TwinSnapshot) -> None:
        bucket = self._by_room.setdefault(snapshot.room_id, [])
        bucket.append(snapshot)
        if len(bucket) > self.max_per_room:
            del bucket[: len(bucket) - self.max_per_room]

    async def list_snapshots(self, room_id: str, limit: int = 50) -> list[TwinSnapshot]:
        return list(reversed(self._by_room.get(room_id, [])))[:limit]

    async def get(self, room_id: str, seq: int) -> TwinSnapshot | None:
        for snap in self._by_room.get(room_id, []):
            if snap.seq == seq:
                return snap
        return None
