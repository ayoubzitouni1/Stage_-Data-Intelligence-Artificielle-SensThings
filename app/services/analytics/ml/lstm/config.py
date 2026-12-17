"""LSTM autoencoder configuration.

One frozen-by-convention dataclass groups every knob of the temporal
pipeline (windowing, network size, optimisation, calibration) so that the
Trainer, the Predictor and the persistence layer always agree on the same
hyper-parameters — the config travels with the saved model exactly like the
feature-names guard travels with the sklearn models in ml/base.py.

Defaults are sized for the platform's reality: sequences of ≤ 64 steps ×
20 features (FEATURE_NAMES) that must train in seconds on a worker CPU.
"""

from dataclasses import asdict, dataclass


@dataclass
class LSTMConfig:
    """Hyper-parameters of the LSTM autoencoder pipeline.

    window_size / stride shape the sliding windows; hidden_size / latent_size
    shape the network; epochs / learning_rate / batch_size / seed drive
    training; threshold is the [0,1] CDF score above which the detector rule
    emits; min_train_windows guards against training on too little data.
    """

    # ── Windowing ──
    window_size: int = 16          # timesteps per window (≤ 64 by design)
    stride: int = 1                # step between consecutive window starts

    # ── Network ──
    hidden_size: int = 16          # LSTM hidden units (encoder and decoder)
    latent_size: int = 8           # bottleneck dimension (last hidden state → latent)

    # ── Optimisation ──
    epochs: int = 30               # maximum epochs (early stopping may end sooner)
    learning_rate: float = 0.01    # Adam step size
    batch_size: int = 32
    seed: int = 42                 # full determinism: init + shuffling
    clip_norm: float = 5.0         # global gradient-norm clipping (BPTT stability)

    # ── Early stopping (validation split) ──
    val_split: float = 0.2         # fraction of windows held out for validation
    patience: int = 5              # epochs without val improvement before stopping
    min_delta: float = 1e-5        # minimum val-loss improvement that resets patience

    # ── Decision / calibration ──
    threshold: float = 0.97        # CDF score above which the rule emits
    min_train_windows: int = 64    # refuse to train below this window count

    def as_dict(self) -> dict[str, float | int]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LSTMConfig":
        """Rebuild from a persisted dict, ignoring unknown keys (forward
        compatibility: an old model dir must load on a newer config)."""
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in known})


__all__ = ["LSTMConfig"]
