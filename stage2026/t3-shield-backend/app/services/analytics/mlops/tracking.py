"""Experiment tracking — one JSON file per run, no server, no database.

Design decisions:
  - one file per run (root/runs/<run_id>.json) written via temp-file +
    os.replace: concurrent runs never touch each other's file and a crashed
    write can't corrupt an existing record — that is the whole "append-safe"
    story, without locks.
  - the injected clock (default time.time) makes lifecycle timestamps
    testable and lets the retraining orchestrator share one clock across
    cooldown logic and run records.
  - run ids embed the millisecond timestamp plus a per-process counter, so
    "newest first" is a simple sort even when two runs start in the same
    clock tick.
  - artifacts are copied (or text is written) under root/artifacts/<run_id>/:
    a run record stays valid even if the original artifact path disappears.
"""

import json
import os
import shutil
import time
import uuid
from itertools import count
from typing import Any, Callable, Iterator


class ExperimentTracker:
    """Filesystem-backed run tracker under `root`."""

    def __init__(self, root: str, clock: Callable[[], float] = time.time):
        self.root = root
        self.clock = clock
        self._runs_dir = os.path.join(root, "runs")
        self._artifacts_dir = os.path.join(root, "artifacts")
        os.makedirs(self._runs_dir, exist_ok=True)
        os.makedirs(self._artifacts_dir, exist_ok=True)
        self._seq: Iterator[int] = count()

    # ── Persistence primitives ──

    def _run_path(self, run_id: str) -> str:
        return os.path.join(self._runs_dir, f"{run_id}.json")

    def _load(self, run_id: str) -> dict[str, Any]:
        path = self._run_path(run_id)
        if not os.path.exists(path):
            raise KeyError(f"Run inconnu: {run_id}")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, run: dict[str, Any]) -> None:
        path = self._run_path(run["run_id"])
        tmp = f"{path}.tmp-{uuid.uuid4().hex[:6]}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(run, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    # ── Run lifecycle ──

    def start_run(self, name: str, params: dict[str, Any] | None = None) -> str:
        started = self.clock()
        seq = next(self._seq)
        run_id = f"{int(started * 1000):013d}-{seq:04d}-{uuid.uuid4().hex[:6]}"
        self._save({
            "run_id": run_id,
            "name": name,
            "params": dict(params or {}),
            "status": "running",
            "started_at": started,
            "ended_at": None,
            "metrics": {},
            "artifacts": [],
            "extra": {},
        })
        return run_id

    def log_metrics(self, run_id: str, metrics: dict[str, float]) -> None:
        run = self._load(run_id)
        run["metrics"].update(metrics)
        self._save(run)

    def log_artifact(self, run_id: str, path_or_text: str, label: str) -> str:
        """Attach a file (copied) or a text blob (written) to a run.

        Returns the stored artifact path.
        """
        run = self._load(run_id)
        dest_dir = os.path.join(self._artifacts_dir, run_id)
        os.makedirs(dest_dir, exist_ok=True)
        if os.path.isfile(path_or_text):
            dest = os.path.join(dest_dir, f"{label}{os.path.splitext(path_or_text)[1]}")
            shutil.copy2(path_or_text, dest)
        else:
            dest = os.path.join(dest_dir, f"{label}.txt")
            with open(dest, "w", encoding="utf-8") as f:
                f.write(path_or_text)
        run["artifacts"].append({"label": label, "path": dest})
        self._save(run)
        return dest

    def end_run(self, run_id: str, status: str, extra: dict[str, Any] | None = None) -> None:
        run = self._load(run_id)
        run["status"] = status
        run["ended_at"] = self.clock()
        if extra:
            run["extra"].update(extra)
        self._save(run)

    # ── Queries ──

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._load(run_id)

    def list_runs(self, name: str | None = None) -> list[dict[str, Any]]:
        """All runs (optionally filtered by name), newest first."""
        runs = []
        for entry in os.listdir(self._runs_dir):
            if entry.endswith(".json"):
                with open(os.path.join(self._runs_dir, entry), encoding="utf-8") as f:
                    run = json.load(f)
                if name is None or run.get("name") == name:
                    runs.append(run)
        runs.sort(key=lambda r: (r.get("started_at", 0.0), r["run_id"]), reverse=True)
        return runs

    def history(self, name: str) -> list[dict[str, Any]]:
        """Chronological metric series for a run name (oldest first)."""
        return [
            {
                "run_id": r["run_id"],
                "started_at": r["started_at"],
                "status": r["status"],
                "metrics": r["metrics"],
            }
            for r in reversed(self.list_runs(name))
        ]
