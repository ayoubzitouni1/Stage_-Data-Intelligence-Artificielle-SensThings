"""Standalone demo server for the anomaly/analytics platform — NO MongoDB,
NO Redis.

V2: the demo now runs the FULL AnalyticsPipeline: rules + ML (an Isolation
Forest auto-trained at startup on synthetic normal patrols, when sklearn is
installed), behavioural profiles, 0-100 risk scores, per-device timeline,
explanations and dataset export.

Launch:  uvicorn app.demo.main:app --port 8100
Open:    http://localhost:8100

This module intentionally never imports app.config / app.database — it must
start without MONGODB_URI or any environment variable.
"""

import asyncio
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse

from app.demo.scenarios import DEMO_ZONES, ROOM_H, ROOM_W, Scenario, build_scenarios
from app.demo.ui import INDEX_HTML
from app.services.analytics import AnalyticsPipeline
from app.services.analytics.evaluation import evaluate_scenarios
from app.services.anomaly import AnomalyEngine, AnomalyEngineConfig
from app.services.anomaly.events import Position, TelemetryEvent
from app.services.anomaly.repository import InMemoryAnomalyRepository

logging.basicConfig(level="INFO", format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("anomaly-demo")

app = FastAPI(title="T3-Shield — Démo plateforme d'analyse comportementale")


def _train_demo_model():
    """Auto-train an Isolation Forest on synthetic NORMAL patrols so the demo
    shows the ML tier working. Returns [] when sklearn isn't installed —
    the demo then runs rules-only, everything else identical."""
    try:
        from app.services.analytics.ml import create_model
    except Exception:
        return []
    try:
        boot = AnalyticsPipeline(zones=DEMO_ZONES)
        rng = random.Random(7)
        t0 = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=6)
        # Several boot devices covering the whole authorized area, with varied
        # walking speeds, pauses, cadences and battery levels — a training set
        # too narrow (one line, one speed) would make the model flag every
        # slightly different NORMAL pattern as anomalous (classic ML false
        # positives; the first demo iteration did exactly that).
        for d_idx in range(4):
            dev = f"BOOT-{d_idx}"
            x, y = rng.uniform(3, 20), rng.uniform(2, 13)
            battery = rng.randint(45, 100)
            t = t0 + timedelta(minutes=d_idx * 7)
            for i in range(250):
                # Cadences and speeds cover everything the NORMAL scenarios
                # do (dt 5 s loops, slow 0.03 m/s inspections, 1.5 m/s walks)
                # — an envelope narrower than real normal behaviour turns the
                # model into a false-positive machine.
                dt = rng.choice([5, 10, 15, 30, 30, 60])
                speed = rng.choice([0.0, 0.03, 0.3, 0.6, 0.9, 1.2, 1.5])
                heading = rng.uniform(0, 6.283)
                import math as _m
                x = max(2.0, min(23.0, x + _m.cos(heading) * speed * dt))
                y = max(2.0, min(13.0, y + _m.sin(heading) * speed * dt))
                t += timedelta(seconds=dt)
                battery = max(15, battery - (1 if i % 12 == 0 else 0))
                boot.process_event(TelemetryEvent(
                    device_id=dev,
                    timestamp=t,
                    position=Position(x=round(x, 2), y=round(y, 2)),
                    mobile_battery_level=battery,
                    device_resources={"temperature_c": rng.uniform(38, 60), "cpu_load_1m": rng.uniform(0.3, 2.5)},
                ))
        X, y_labels = boot.dataset.feature_matrix()
        X_normal = [row for row, label in zip(X, y_labels) if label == 0]
        model = create_model("isolation_forest")
        model.fit(X_normal)
        logger.info("Demo Isolation Forest trained on %d normal samples", len(X_normal))
        return [model]
    except Exception:
        logger.exception("Demo model training failed — running rules-only")
        return []


# Full analytics pipeline — positions are simulated, so expect_position=True.
_ml_models = _train_demo_model()
pipeline = AnalyticsPipeline(
    engine=AnomalyEngine(config=AnomalyEngineConfig(expect_position=True), zones=DEMO_ZONES),
    ml_models=_ml_models,
    ml_threshold=0.995,  # fire only on events more anomalous than 99.5 % of training
)
repository = InMemoryAnomalyRepository()

_clients: set[WebSocket] = set()
_run_lock = asyncio.Lock()

EVENT_DELAY_S = 0.12
SCENARIO_DELAY_S = 0.8


async def _broadcast(message: dict) -> None:
    dead = []
    payload = json.dumps(message, default=str)
    for ws in _clients:
        try:
            await ws.send_text(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _clients.discard(ws)


async def _emit_anomalies(anomalies, explanations) -> None:
    if not anomalies:
        return
    await repository.save(anomalies)
    ex_map = {e.anomaly_id: e for e in explanations}
    for a in anomalies:
        ex = ex_map.get(a.id)
        await _broadcast({
            "type": "anomaly",
            "data": a.model_dump(mode="json"),
            "explanation": ex.model_dump(mode="json") if ex else None,
        })


async def _run_scenario(sc: Scenario) -> dict:
    pipeline.reset_device(sc.device_id)

    await _broadcast({
        "type": "scenario_start",
        "name": sc.name, "label": sc.label, "description": sc.description,
        "expected": sc.expected, "device_id": sc.device_id,
    })

    detected: list[str] = []
    for kind, payload in sc.steps:
        if kind == "event":
            res = pipeline.process_event(payload)
            await _broadcast({
                "type": "telemetry",
                "device_id": payload.device_id,
                "t": payload.timestamp.isoformat(),
                "x": payload.position.x if payload.position else None,
                "y": payload.position.y if payload.position else None,
                "battery": payload.mobile_battery_level,
                "healthy": payload.device_status == "ok",
            })
            await _broadcast({
                "type": "risk",
                "device_id": sc.device_id,
                "risk": res.risk.risk,
                "level": res.risk.level,
                "components": {
                    "rules": res.risk.rule_component,
                    "ml": res.risk.ml_component,
                    "profile": res.risk.profile_component,
                },
            })
            detected.extend(a.rule_id for a in res.anomalies)
            await _emit_anomalies(res.anomalies, res.explanations)
        else:
            sweep = pipeline.sweep(now=payload, device_ids=[sc.device_id])
            await _broadcast({"type": "sweep", "device_id": sc.device_id, "at": payload.isoformat()})
            detected.extend(a.rule_id for a in sweep.anomalies)
            await _emit_anomalies(sweep.anomalies, sweep.explanations)
            for device_id, breakdown in sweep.risks.items():
                await _broadcast({
                    "type": "risk", "device_id": device_id,
                    "risk": breakdown.risk, "level": breakdown.level,
                    "components": {
                        "rules": breakdown.rule_component,
                        "ml": breakdown.ml_component,
                        "profile": breakdown.profile_component,
                    },
                })
        await asyncio.sleep(EVENT_DELAY_S)

    # Verdict on the scenario CONTRACT (deterministic rules). ML detections
    # are bonus intelligence, not part of the expected set — a scenario must
    # not FAIL because the Isolation Forest also flagged it.
    detected_rules = {r for r in set(detected) if not r.startswith("ML_")}
    result = {
        "type": "scenario_end",
        "name": sc.name, "label": sc.label,
        "expected": sc.expected,
        "detected": sorted(set(detected)),
        "pass": detected_rules == set(sc.expected),
    }
    await _broadcast(result)
    return result


# ── Routes ───────────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML


@app.get("/api/state")
async def state() -> dict:
    return {
        "room": {"w": ROOM_W, "h": ROOM_H},
        "zones": [z.model_dump() for z in DEMO_ZONES],
        "rules": pipeline.engine.rules_catalog(),
        "ml_models": [m.name for m in pipeline.ml_models if getattr(m, "fitted", False)],
        "scenarios": [
            {"name": s.name, "label": s.label, "description": s.description, "expected": s.expected}
            for s in build_scenarios()
        ],
        "anomalies": [a.model_dump(mode="json") for a in await repository.list(limit=200)],
        "risks": [pipeline.risk.last(d).model_dump(mode="json") for d in pipeline.risk.device_ids() if pipeline.risk.last(d)],
        "dataset_rows": len(pipeline.dataset) if pipeline.dataset else 0,
    }


@app.get("/api/risk")
async def risk_list() -> dict:
    out = []
    for device_id in pipeline.risk.device_ids():
        b = pipeline.risk.last(device_id)
        if b:
            out.append(b.model_dump(mode="json"))
    out.sort(key=lambda r: -r["risk"])
    return {"items": out}


@app.get("/api/timeline/{device_id}")
async def timeline(device_id: str, limit: int = 100) -> dict:
    entries = pipeline.timeline.get(device_id, limit=limit)
    return {"device_id": device_id, "entries": [e.model_dump(mode="json") for e in entries]}


@app.get("/api/trajectory/{device_id}")
async def trajectory(device_id: str) -> dict:
    traj = pipeline.trajectory.get(device_id)
    if traj is None:
        raise HTTPException(status_code=404, detail="Unknown device")
    return traj.as_dict()


@app.get("/api/profile/{device_id}")
async def profile(device_id: str) -> dict:
    p = pipeline.profiles.get(device_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Unknown device")
    body = p.as_dict()
    baselines = {}
    for feature, w in body["stats"].items():
        count, mean = int(w["count"]), float(w["mean"])
        std = (float(w["m2"]) / (count - 1)) ** 0.5 if count >= 2 else 0.0
        baselines[feature] = {"count": count, "mean": round(mean, 3), "std": round(std, 3)}
    return {"device_id": device_id, "n_events": body["n_events"], "baselines": baselines}


@app.get("/api/dataset.csv")
async def dataset_csv() -> PlainTextResponse:
    if pipeline.dataset is None:
        raise HTTPException(status_code=404, detail="Dataset disabled")
    return PlainTextResponse(
        pipeline.dataset.to_csv_text(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=t3shield-dataset.csv"},
    )


@app.get("/api/metrics")
async def metrics() -> dict:
    """Rule-quality evaluation over the labeled scenarios (P/R/F1/FPR)."""
    report = evaluate_scenarios()
    return report.model_dump()


@app.post("/api/scenario/{name}")
async def run_one(name: str) -> dict:
    scenarios = {s.name: s for s in build_scenarios()}
    if name not in scenarios:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    if _run_lock.locked():
        raise HTTPException(status_code=409, detail="A scenario is already running")

    async def _task():
        async with _run_lock:
            await _run_scenario(scenarios[name])

    asyncio.create_task(_task())
    return {"started": name}


@app.post("/api/run-demo")
async def run_demo() -> dict:
    if _run_lock.locked():
        raise HTTPException(status_code=409, detail="A scenario is already running")

    async def _task():
        async with _run_lock:
            results = []
            for sc in build_scenarios():
                results.append(await _run_scenario(sc))
                await asyncio.sleep(SCENARIO_DELAY_S)
            passed = sum(1 for r in results if r["pass"])
            await _broadcast({"type": "demo_end", "total": len(results), "passed": passed})

    asyncio.create_task(_task())
    return {"started": "all"}


@app.post("/api/reset")
async def reset() -> dict:
    pipeline.reset()
    repository.clear()
    await _broadcast({"type": "reset"})
    return {"reset": True}


@app.post("/api/event")
async def inject_event(event: dict) -> dict:
    try:
        ev = TelemetryEvent(**event)
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))
    res = pipeline.process_event(ev)
    await _emit_anomalies(res.anomalies, res.explanations)
    return {
        "accepted": True,
        "anomalies": [a.rule_id for a in res.anomalies],
        "risk": res.risk.risk,
        "level": res.risk.level,
    }


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    _clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(ws)
