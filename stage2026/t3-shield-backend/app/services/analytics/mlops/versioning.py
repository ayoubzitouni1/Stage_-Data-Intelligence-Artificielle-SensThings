"""Dataset versioning — content-addressed snapshots of feature matrices.

Design decisions:
  - the version id IS the (short) SHA-256 of the canonical CSV content:
    snapshotting the same rows twice yields the same id and no duplicate
    storage — reproducibility comes free, no counter to coordinate.
  - canonical form: FEATURE_NAMES header + repr()-formatted floats, so
    hashing is byte-stable across processes and platforms.
  - plain CSV + JSON manifest on disk, no database: datasets must remain
    inspectable with a text editor and survive any refactor of this package.
  - manifests carry an optional `parent` version so a retraining lineage
    (which snapshot a model was trained on, derived from which) is auditable.
"""

import csv
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Sequence

from app.services.analytics.features import FEATURE_NAMES

_SHORT = 12  # hex chars kept for the version id


class DatasetVersioning:
    """Filesystem store of immutable dataset snapshots under `root`."""

    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)

    # ── Canonical content ──

    @staticmethod
    def _canonical(rows: Sequence[Sequence[float]]) -> str:
        lines = [",".join(FEATURE_NAMES)]
        n = len(FEATURE_NAMES)
        for row in rows:
            if len(row) != n:
                raise ValueError(
                    f"Ligne de {len(row)} valeurs, {n} attendues (ordre FEATURE_NAMES)."
                )
            lines.append(",".join(repr(float(v)) for v in row))
        return "\n".join(lines) + "\n"

    def _dir(self, version_id: str) -> str:
        return os.path.join(self.root, version_id)

    # ── API ──

    def snapshot(
        self,
        rows: Sequence[Sequence[float]],
        metadata: dict[str, Any] | None = None,
        parent: str | None = None,
    ) -> str:
        """Persist `rows` and return the content-derived version id.

        Idempotent: identical rows return the existing version untouched.
        """
        content = self._canonical(rows)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        version_id = digest[:_SHORT]
        vdir = self._dir(version_id)
        if os.path.isdir(vdir):
            return version_id  # same content already snapshotted

        os.makedirs(vdir, exist_ok=True)
        with open(os.path.join(vdir, "data.csv"), "w", encoding="utf-8", newline="") as f:
            f.write(content)
        manifest = {
            "version": version_id,
            "sha256": digest,
            "row_count": len(rows),
            "columns": list(FEATURE_NAMES),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "metadata": dict(metadata or {}),
            "parent": parent,
        }
        with open(os.path.join(vdir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        return version_id

    def get(self, version_id: str) -> dict[str, Any]:
        """Manifest of a version. Raises KeyError if unknown."""
        path = os.path.join(self._dir(version_id), "manifest.json")
        if not os.path.exists(path):
            raise KeyError(f"Version de dataset inconnue: {version_id}")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def load_rows(self, version_id: str) -> list[list[float]]:
        """Reload the feature matrix of a snapshot (for retraining)."""
        path = os.path.join(self._dir(version_id), "data.csv")
        if not os.path.exists(path):
            raise KeyError(f"Version de dataset inconnue: {version_id}")
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)  # header
            return [[float(v) for v in row] for row in reader if row]

    def list(self) -> list[dict[str, Any]]:
        """All manifests, oldest first (by created_at)."""
        manifests = []
        for entry in os.listdir(self.root):
            path = os.path.join(self.root, entry, "manifest.json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    manifests.append(json.load(f))
        manifests.sort(key=lambda m: m.get("created_at", ""))
        return manifests

    def diff(self, version_a: str, version_b: str) -> dict[str, Any]:
        """Row-count and content-hash comparison of two snapshots."""
        a, b = self.get(version_a), self.get(version_b)
        return {
            "version_a": version_a,
            "version_b": version_b,
            "row_count_a": a["row_count"],
            "row_count_b": b["row_count"],
            "row_delta": b["row_count"] - a["row_count"],
            "identical": a["sha256"] == b["sha256"],
        }
