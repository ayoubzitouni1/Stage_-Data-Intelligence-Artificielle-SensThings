"""Trainer — normal windows in, fitted Predictor out.

Training regime (one-class, like every model in ml/models.py): the input
windows are assumed NORMAL; the autoencoder learns to reconstruct them and
the calibration CDF is computed on their reconstruction errors.

Design decisions:
  - Validation split + early stopping on val-loss plateau: the autoencoder
    must generalise to unseen normal windows, not memorise the training
    ones — a memorising AE reconstructs everything (anomalies included) and
    detects nothing. Best-epoch weights are restored at the end.
  - The normalizer is fitted on the full training set BEFORE the split:
    it is descriptive state (feature ranges of normality), not a learned
    parameter that could overfit.
  - Calibration errors are computed on ALL provided windows with the final
    (best) weights, capped at the same 2000 samples as ml/base.py.
  - Determinism: the split and every epoch's shuffle come from
    ``np.random.default_rng(config.seed)``.
"""

import logging
from typing import Any

from app.services.analytics.ml.lstm.config import LSTMConfig
from app.services.analytics.ml.lstm.model import LSTMAutoencoder
from app.services.analytics.ml.lstm.predictor import Predictor
from app.services.analytics.ml.lstm.windows import MinMaxNormalizer, Window

logger = logging.getLogger(__name__)

_CALIBRATION_MAX = 2000  # mirror ml/base.py


class Trainer:
    """Fits normalizer + LSTMAutoencoder on normal windows, calibrates the CDF.

    After train(): ``history`` holds one {"epoch", "train_loss", "val_loss"}
    dict per epoch run and ``epochs_run`` the actual count (early stopping
    may end before config.epochs).
    """

    def __init__(self, config: LSTMConfig | None = None):
        self.config = config or LSTMConfig()
        self.history: list[dict[str, float]] = []
        self.epochs_run: int = 0

    def train(self, windows: list[Window]) -> Predictor:
        cfg = self.config
        if len(windows) < cfg.min_train_windows:
            raise ValueError(
                f"lstm_autoencoder: au moins {cfg.min_train_windows} fenêtres "
                f"normales requises (reçu {len(windows)})"
            )

        import numpy as np

        normalizer = MinMaxNormalizer().fit(windows)
        x = np.asarray([normalizer.transform(w) for w in windows], dtype=float)

        rng = np.random.default_rng(cfg.seed)
        order = rng.permutation(len(x))
        n_val = max(1, int(len(x) * cfg.val_split))
        val_idx, train_idx = order[:n_val], order[n_val:]
        x_train, x_val = x[train_idx], x[val_idx]

        model = LSTMAutoencoder(n_features=x.shape[2], config=cfg)

        self.history = []
        best_val = float("inf")
        best_weights: dict[str, Any] | None = None
        patience_left = cfg.patience
        for epoch in range(cfg.epochs):
            epoch_order = rng.permutation(len(x_train))
            loss_sum = 0.0
            for start in range(0, len(x_train), cfg.batch_size):
                batch = x_train[epoch_order[start:start + cfg.batch_size]]
                loss_sum += model.train_batch(batch) * len(batch)
            train_loss = loss_sum / len(x_train)
            val_loss = float(model.errors(x_val).mean())
            self.history.append(
                {"epoch": float(epoch + 1), "train_loss": train_loss, "val_loss": val_loss}
            )
            if val_loss < best_val - cfg.min_delta:
                best_val = val_loss
                best_weights = model.get_weights()
                patience_left = cfg.patience
            else:
                patience_left -= 1
                if patience_left <= 0:
                    logger.info(
                        "lstm_autoencoder: early stop at epoch %d (best val %.6f)",
                        epoch + 1, best_val,
                    )
                    break
        self.epochs_run = len(self.history)
        if best_weights is not None:
            model.set_weights(best_weights)

        calibration = sorted(float(e) for e in model.errors(x[:_CALIBRATION_MAX]))
        logger.info(
            "lstm_autoencoder fitted on %d windows (%d epochs, val loss %.6f)",
            len(windows), self.epochs_run, best_val,
        )
        return Predictor(
            config=cfg,
            model=model,
            normalizer=normalizer,
            calibration=calibration,
        )


__all__ = ["Trainer"]
