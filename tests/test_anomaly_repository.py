"""In-memory repository behaves like the Mongo one (same protocol)."""

import asyncio
from datetime import datetime, timedelta

from app.services.anomaly.events import AnomalyEvent, Severity
from app.services.anomaly.repository import InMemoryAnomalyRepository

T0 = datetime(2026, 7, 15, 9, 0, 0)


def make(i: int, severity=Severity.HIGH, device="D1", status="open") -> AnomalyEvent:
    return AnomalyEvent(
        client_id="C1",
        device_id=device,
        rule_id="ABNORMAL_SPEED",
        category="movement",
        severity=severity,
        title="t",
        message="m",
        detected_at=T0 + timedelta(minutes=i),
        status=status,
    )


def test_save_list_filters_and_pagination():
    async def run():
        repo = InMemoryAnomalyRepository()
        await repo.save([make(i) for i in range(5)])
        await repo.save([make(9, severity=Severity.LOW, device="D2")])

        assert len(await repo.list()) == 6
        assert len(await repo.list(device_id="D2")) == 1
        assert len(await repo.list(severity=Severity.HIGH)) == 5
        # newest first
        newest = (await repo.list(limit=1))[0]
        assert newest.detected_at == T0 + timedelta(minutes=9)
        # pagination
        page2 = await repo.list(limit=2, offset=2)
        assert len(page2) == 2

    asyncio.run(run())


def test_update_status():
    async def run():
        repo = InMemoryAnomalyRepository()
        a = make(0)
        await repo.save([a])
        assert await repo.update_status(a.id, "acknowledged")
        assert (await repo.list(status="acknowledged"))[0].id == a.id
        assert not await repo.update_status("nope", "resolved")

    asyncio.run(run())
