"""Model registry — versioned artifact store with a champion pointer.

Design decisions:
  - the registry stores OPAQUE artifacts (a .joblib file or a whole model
    directory): it never loads models, so it works identically for the
    sklearn detectors (analytics/ml/base.py) and the NumPy LSTM — and it
    imports neither.
  - sequential human-readable versions ("v0001") per model name: unlike
    datasets, model versions are events in time, and supervisors compare
    "v0003 vs v0004", not hashes.
  - champion.json holds the current champion plus the promotion HISTORY as a
    stack, which makes rollback() a pop — no guessing which version was live
    before.
  - artifacts are never deleted: rollback is only ever a pointer move, and a
    bad promotion can always be audited afterwards.
"""

import json
import os
import shutil
from datetime import datetime, timezone
from typing import Any, Sequence


class ModelRegistry:
    """Filesystem registry under `root`: root/<name>/vNNNN/ + champion.json."""

    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)

    # ── Paths ──

    def _model_dir(self, name: str) -> str:
        return os.path.join(self.root, name)

    def _version_dir(self, name: str, version: str) -> str:
        return os.path.join(self._model_dir(name), version)

    def _champion_path(self, name: str) -> str:
        return os.path.join(self._model_dir(name), "champion.json")

    # ── Champion pointer ──

    def _read_champion(self, name: str) -> dict[str, Any]:
        path = self._champion_path(name)
        if not os.path.exists(path):
            return {"champion": None, "history": []}
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _write_champion(self, name: str, state: dict[str, Any]) -> None:
        with open(self._champion_path(name), "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    # ── API ──

    def register(
        self,
        artifact_path: str,
        name: str,
        metrics: dict[str, float],
        params: dict[str, Any] | None = None,
        dataset_version: str | None = None,
        tags: Sequence[str] | None = None,
    ) -> str:
        """Copy an artifact (file or directory) into a new version. → "vNNNN"."""
        if not os.path.exists(artifact_path):
            raise FileNotFoundError(f"Artefact introuvable: {artifact_path}")
        existing = self.list_versions(name)
        next_num = 1 + max((int(m["version"][1:]) for m in existing), default=0)
        version = f"v{next_num:04d}"
        vdir = self._version_dir(name, version)
        os.makedirs(vdir, exist_ok=True)

        basename = os.path.basename(os.path.normpath(artifact_path))
        dest = os.path.join(vdir, basename)
        if os.path.isdir(artifact_path):
            shutil.copytree(artifact_path, dest)
        else:
            shutil.copy2(artifact_path, dest)

        metadata = {
            "name": name,
            "version": version,
            "artifact": basename,
            "metrics": dict(metrics),
            "params": dict(params or {}),
            "dataset_version": dataset_version,
            "tags": list(tags or []),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with open(os.path.join(vdir, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        return version

    def get_metadata(self, name: str, version: str) -> dict[str, Any]:
        path = os.path.join(self._version_dir(name, version), "metadata.json")
        if not os.path.exists(path):
            raise KeyError(f"Version inconnue pour le modèle '{name}': {version}")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def artifact_path(self, name: str, version: str) -> str:
        """Absolute path of a version's stored artifact."""
        meta = self.get_metadata(name, version)
        return os.path.join(self._version_dir(name, version), meta["artifact"])

    def list_versions(self, name: str) -> list[dict[str, Any]]:
        """Metadata of every version of a model, oldest first."""
        mdir = self._model_dir(name)
        if not os.path.isdir(mdir):
            return []
        versions = []
        for entry in sorted(os.listdir(mdir)):
            path = os.path.join(mdir, entry, "metadata.json")
            if entry.startswith("v") and os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    versions.append(json.load(f))
        return versions

    def get_champion(self, name: str) -> dict[str, Any] | None:
        """Metadata of the current champion, or None if never promoted."""
        state = self._read_champion(name)
        if not state["champion"]:
            return None
        return self.get_metadata(name, state["champion"])

    def promote(self, name: str, version: str) -> None:
        """Make `version` the champion; the previous champion goes to history."""
        self.get_metadata(name, version)  # validate existence
        state = self._read_champion(name)
        if state["champion"] == version:
            return
        if state["champion"]:
            state["history"].append(state["champion"])
        state["champion"] = version
        self._write_champion(name, state)

    def rollback(self, name: str) -> str:
        """Restore the previous champion. Returns the restored version."""
        state = self._read_champion(name)
        if not state["history"]:
            raise ValueError(f"Aucune version précédente pour le modèle '{name}' — rollback impossible.")
        state["champion"] = state["history"].pop()
        self._write_champion(name, state)
        return state["champion"]

    def compare(self, name: str, version_a: str, version_b: str) -> dict[str, Any]:
        """Metric-by-metric comparison of two stored versions (b - a deltas)."""
        a = self.get_metadata(name, version_a)
        b = self.get_metadata(name, version_b)
        keys = sorted(set(a["metrics"]) | set(b["metrics"]))
        metrics: dict[str, dict[str, float | None]] = {}
        for k in keys:
            va, vb = a["metrics"].get(k), b["metrics"].get(k)
            delta = (vb - va) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) else None
            metrics[k] = {"a": va, "b": vb, "delta": delta}
        return {"name": name, "version_a": version_a, "version_b": version_b, "metrics": metrics}
