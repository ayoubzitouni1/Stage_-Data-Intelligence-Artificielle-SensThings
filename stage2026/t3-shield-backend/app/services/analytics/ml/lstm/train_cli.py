"""Offline training CLI for the LSTM autoencoder.

Usage (from the repo root, venv with numpy/joblib):

    python -m app.services.analytics.ml.lstm.train_cli \
        --input dataset.csv --output models/lstm [--window 16 --epochs 30 ...]

Input: the V2 dataset CSV written by app/services/analytics/dataset.py
(only rows with no anomaly label are used — one-class training).
Output: a model directory loadable with persistence.load() and pluggable
into the engine through LSTMTemporalDetector.

Kept argparse-only and print-based on purpose: this is an operator tool,
not a service — it must run anywhere the training data lives.
"""

import argparse
import time

from app.services.analytics.ml.lstm import persistence
from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.dataset import SequenceDatasetBuilder
from app.services.analytics.ml.lstm.trainer import Trainer

_DEFAULTS = LSTMConfig()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.services.analytics.ml.lstm.train_cli",
        description="Entraîne l'autoencodeur LSTM sur un dataset CSV V2 "
                    "(fenêtres normales uniquement) et sauvegarde le modèle.",
    )
    parser.add_argument("--input", required=True, help="CSV dataset (format analytics/dataset.py)")
    parser.add_argument("--output", required=True, help="répertoire de sortie du modèle")
    parser.add_argument("--window", type=int, default=_DEFAULTS.window_size, help="taille de fenêtre (pas de temps)")
    parser.add_argument("--stride", type=int, default=_DEFAULTS.stride, help="pas entre fenêtres")
    parser.add_argument("--hidden", type=int, default=_DEFAULTS.hidden_size, help="unités cachées LSTM")
    parser.add_argument("--latent", type=int, default=_DEFAULTS.latent_size, help="dimension latente")
    parser.add_argument("--epochs", type=int, default=_DEFAULTS.epochs, help="époques max")
    parser.add_argument("--lr", type=float, default=_DEFAULTS.learning_rate, help="taux d'apprentissage Adam")
    parser.add_argument("--batch", type=int, default=_DEFAULTS.batch_size, help="taille de batch")
    parser.add_argument("--seed", type=int, default=_DEFAULTS.seed, help="graine aléatoire")
    parser.add_argument("--threshold", type=float, default=_DEFAULTS.threshold, help="seuil de score CDF [0,1]")
    parser.add_argument(
        "--min-train-windows", type=int, default=_DEFAULTS.min_train_windows,
        help="nombre minimal de fenêtres normales requises",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = LSTMConfig(
        window_size=args.window,
        stride=args.stride,
        hidden_size=args.hidden,
        latent_size=args.latent,
        epochs=args.epochs,
        learning_rate=args.lr,
        batch_size=args.batch,
        seed=args.seed,
        threshold=args.threshold,
        min_train_windows=args.min_train_windows,
    )

    windows = SequenceDatasetBuilder(config).windows_from_csv(args.input)
    print(f"Dataset: {args.input} -> {len(windows)} fenêtres normales "
          f"({config.window_size} pas, stride {config.stride})")

    trainer = Trainer(config)
    t0 = time.perf_counter()
    predictor = trainer.train(windows)
    elapsed = time.perf_counter() - t0

    last = trainer.history[-1] if trainer.history else {}
    path = persistence.save(predictor, args.output)
    print(f"Entraînement: {trainer.epochs_run} époques en {elapsed:.1f}s "
          f"(loss train {last.get('train_loss', float('nan')):.6f}, "
          f"val {last.get('val_loss', float('nan')):.6f})")
    print(f"Calibration: {len(predictor.calibration)} erreurs, seuil {config.threshold}")
    print(f"Modèle sauvegardé: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
