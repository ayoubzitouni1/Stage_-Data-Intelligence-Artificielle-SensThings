"""Normal-only sequence dataset construction.

The LSTM autoencoder trains in the same one-class regime as the sklearn
models (ml/models.py): NORMAL windows only. This module turns two input
shapes into training windows:

  - in-memory feature rows (FeatureVector or raw FEATURE_NAMES-ordered lists)
    that the caller already knows to be one contiguous normal sequence;
  - the V2 CSV dataset written by app/services/analytics/dataset.py
    (columns = CONTEXT + FEATURE_NAMES + LABELS, weak rule labels).

Design decisions for the CSV path:
  - "normal" = the ``anomaly_rules`` label column is empty. Rule labels are
    weak supervision, but excluding anything a rule flagged is exactly the
    conservative choice for one-class training.
  - Rows are grouped per device and sorted by timestamp: a window must be a
    real temporal sequence of ONE device.
  - An anomalous row BREAKS the run — the rows before and after it are never
    stitched into one window. Bridging over an excluded row would fabricate
    a temporal transition that never happened.
"""

import csv
from collections.abc import Sequence

from app.services.analytics.dataset import CONTEXT_COLUMNS, LABEL_COLUMNS
from app.services.analytics.features import FEATURE_NAMES, FeatureVector
from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.windows import Window, WindowGenerator


class SequenceDatasetBuilder:
    """Feature rows / V2 CSV → normal-only training windows."""

    def __init__(self, config: LSTMConfig | None = None):
        self.config = config or LSTMConfig()
        self._generator = WindowGenerator(self.config.window_size, self.config.stride)

    def windows_from_rows(
        self, rows: Sequence[FeatureVector | Sequence[float]]
    ) -> list[Window]:
        """Windows from ONE contiguous, already-normal sequence of rows."""
        return self._generator.generate(rows)

    def windows_from_csv(self, path: str) -> list[Window]:
        """Normal-only windows from a V2 dataset CSV (per-device runs)."""
        # device_id → list of (timestamp, is_normal, feature_row)
        per_device: dict[str, list[tuple[str, bool, list[float]]]] = {}
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            header = reader.fieldnames or []
            missing = [c for c in FEATURE_NAMES if c not in header]
            if missing:
                raise ValueError(
                    f"Dataset CSV invalide: colonnes de features manquantes {missing} "
                    f"(attendu la mise en page de analytics/dataset.py: "
                    f"{CONTEXT_COLUMNS + ['<features>'] + LABEL_COLUMNS})"
                )
            for record in reader:
                device_id = record.get("device_id", "") or ""
                is_normal = not (record.get("anomaly_rules") or "").strip()
                features = [float(record[name] or 0.0) for name in FEATURE_NAMES]
                per_device.setdefault(device_id, []).append(
                    (record.get("timestamp", "") or "", is_normal, features)
                )

        windows: list[Window] = []
        for records in per_device.values():
            # ISO-8601 timestamps sort correctly as strings.
            records.sort(key=lambda r: r[0])
            run: list[list[float]] = []
            for _, is_normal, features in records:
                if is_normal:
                    run.append(features)
                else:
                    # Anomalous row: close the current run, never bridge over it.
                    windows.extend(self._generator.generate(run))
                    run = []
            windows.extend(self._generator.generate(run))
        return windows


__all__ = ["SequenceDatasetBuilder"]
