"""Digital twin of exam rooms (V3, Part 8).

A DigitalTwin maintains, in memory, the live state of each room: devices with
their filtered positions and risk levels, zones, recent paths, incidents and
heatmap hooks. Every mutation is journaled, so a session can be replayed
deterministically (play / pause / seek / speed) by the ReplayEngine.

Pure compute — persistence of snapshots/journals goes through the
SnapshotStore port (InMemory here, Mongo in the bridge).
"""

from app.services.analytics.digital_twin.models import (
    Candidate,
    Incident,
    Room,
    TwinDevice,
    TwinEvent,
    TwinSnapshot,
)
from app.services.analytics.digital_twin.replay import ReplayEngine
from app.services.analytics.digital_twin.snapshots import (
    InMemorySnapshotStore,
    SnapshotStore,
)
from app.services.analytics.digital_twin.twin import DigitalTwin

__all__ = [
    "Candidate",
    "DigitalTwin",
    "InMemorySnapshotStore",
    "Incident",
    "ReplayEngine",
    "Room",
    "SnapshotStore",
    "TwinDevice",
    "TwinEvent",
    "TwinSnapshot",
]
