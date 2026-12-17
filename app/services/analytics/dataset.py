"""Training-dataset accumulation and export.

Every event that flows through the pipeline can be captured as one dataset
row: the FeatureVector columns + context + weak labels (the rule_ids that
fired on that event). Rule labels are WEAK supervision — good enough to
bootstrap unsupervised model validation and threshold studies; human-reviewed
labels can replace/augment them later (the `label_source` column keeps them
distinguishable).

Export: CSV via stdlib (zero dependency), Parquet via pandas/pyarrow when
installed (requirements-ml.txt).
"""

import csv
import io
from dataclasses import dataclass
from datetime import datetime

from app.services.analytics.features import FEATURE_NAMES, FeatureVector

CONTEXT_COLUMNS = ["timestamp", "device_id", "client_id", "org_unit_id"]
LABEL_COLUMNS = ["anomaly_rules", "anomaly_count", "max_severity", "label_source"]
ALL_COLUMNS = CONTEXT_COLUMNS + FEATURE_NAMES + LABEL_COLUMNS

_SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


@dataclass
class DatasetRow:
    timestamp: datetime
    device_id: str
    client_id: str
    org_unit_id: str | None
    features: list[float]
    anomaly_rules: list[str]
    max_severity: str | None
    label_source: str = "rules"  # rules | human | none

    def as_list(self) -> list:
        return [
            self.timestamp.isoformat(),
            self.device_id,
            self.client_id,
            self.org_unit_id or "",
            *self.features,
            "|".join(sorted(self.anomaly_rules)),
            len(self.anomaly_rules),
            self.max_severity or "",
            self.label_source,
        ]


class DatasetBuilder:
    def __init__(self, max_rows: int = 100_000):
        self.max_rows = max_rows
        self._rows: list[DatasetRow] = []

    def add(
        self,
        fv: FeatureVector,
        *,
        client_id: str = "",
        org_unit_id: str | None = None,
        anomaly_rules: list[str] | None = None,
        severities: list[str] | None = None,
    ) -> None:
        if len(self._rows) >= self.max_rows:
            # Bounded: drop oldest (dataset building is best-effort, never OOM).
            self._rows.pop(0)
        max_sev = None
        if severities:
            max_sev = max(severities, key=lambda s: _SEVERITY_RANK.get(s, 0))
        self._rows.append(DatasetRow(
            timestamp=fv.timestamp,
            device_id=fv.device_id,
            client_id=client_id,
            org_unit_id=org_unit_id,
            features=fv.as_list(),
            anomaly_rules=list(anomaly_rules or []),
            max_severity=max_sev,
            label_source="rules" if anomaly_rules else "none",
        ))

    def __len__(self) -> int:
        return len(self._rows)

    def clear(self) -> None:
        self._rows.clear()

    # ── Exports ──

    def to_csv_text(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(ALL_COLUMNS)
        for row in self._rows:
            w.writerow(row.as_list())
        return buf.getvalue()

    def to_csv(self, path: str) -> int:
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(self.to_csv_text())
        return len(self._rows)

    def to_parquet(self, path: str) -> int:
        """Requires pandas + pyarrow (requirements-ml.txt)."""
        try:
            import pandas as pd
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(
                "Parquet export requires pandas/pyarrow: pip install -r requirements-ml.txt"
            ) from e
        df = pd.DataFrame([r.as_list() for r in self._rows], columns=ALL_COLUMNS)
        df.to_parquet(path, index=False)
        return len(self._rows)

    def feature_matrix(self) -> tuple[list[list[float]], list[int]]:
        """(X, y) for model training/eval — y is 1 when any rule fired (weak label)."""
        X = [r.features for r in self._rows]
        y = [1 if r.anomaly_rules else 0 for r in self._rows]
        return X, y
