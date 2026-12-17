"""Training CLI — fit anomaly models from an exported dataset.

Usage:
  python -m app.services.analytics.ml.train --dataset dataset.csv --out models/
  python -m app.services.analytics.ml.train --dataset d.csv --model isolation_forest --out models/

Regime: one-class training on NORMAL rows only (anomaly_count == 0) — the
rule labels act as a weak filter to keep obviously-anomalous events out of
the "normal" envelope. Held-out labeled rows give an indicative evaluation
(see evaluation.evaluate_model): treat it as a smoke check, not a benchmark —
the labels come from the same rules the models are meant to complement.
"""

import argparse
import csv
import os
import sys

from app.services.analytics.features import FEATURE_NAMES
from app.services.analytics.ml.registry import MODEL_NAMES, create_model


def load_dataset(path: str) -> tuple[list[list[float]], list[int]]:
    """Read an exported dataset CSV → (X, y) with y = 1 if any rule fired."""
    X: list[list[float]] = []
    y: list[int] = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [c for c in FEATURE_NAMES if c not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"Colonnes features manquantes dans {path}: {missing}")
        for row in reader:
            X.append([float(row[c] or 0.0) for c in FEATURE_NAMES])
            y.append(1 if int(row.get("anomaly_count") or 0) > 0 else 0)
    return X, y


def main() -> None:
    parser = argparse.ArgumentParser(description="Entraîne les modèles d'anomalies T3-Shield")
    parser.add_argument("--dataset", required=True, help="CSV exporté par DatasetBuilder")
    parser.add_argument("--model", default="all", choices=MODEL_NAMES + ["all"])
    parser.add_argument("--out", default="models", help="Répertoire de sortie des .joblib")
    args = parser.parse_args()

    X, y = load_dataset(args.dataset)
    X_normal = [x for x, label in zip(X, y) if label == 0]
    print(f"Dataset: {len(X)} lignes ({len(X_normal)} normales, {sum(y)} anormales)")
    if len(X_normal) < 20:
        sys.exit("Trop peu de lignes normales pour entraîner (< 20)")

    os.makedirs(args.out, exist_ok=True)
    names = MODEL_NAMES if args.model == "all" else [args.model]
    for name in names:
        model = create_model(name)
        model.fit(X_normal)
        path = os.path.join(args.out, f"{name}.joblib")
        model.save(path)
        # Indicative check on the labeled rows.
        from app.services.analytics.evaluation import evaluate_model

        report = evaluate_model(model, X, y)
        print(
            f"  {name:<18} → {path}  "
            f"(precision={report['precision']:.2f} recall={report['recall']:.2f} "
            f"f1={report['f1']:.2f} fpr={report['fpr']:.2f})"
        )
    print("Terminé.")


if __name__ == "__main__":
    main()
