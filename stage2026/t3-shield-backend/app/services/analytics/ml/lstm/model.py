"""LSTM autoencoder in pure NumPy — forward, BPTT and Adam by hand.

Why pure NumPy (see backend_docs/v3-architecture.md §6): torch/tf are heavy
dependencies for a worker image, and the platform's sequences (≤ 64 steps ×
20 features) train in seconds on CPU. Owning the ~200 lines of math keeps
the deployment footprint identical to the sklearn models.

Architecture (Keras-style "repeat vector" autoencoder):

    x (B,T,D) ─► encoder LSTM (H) ─► h_T ─► linear ─► latent (L)
    latent repeated T times ─► decoder LSTM (H) ─► linear ─► x̂ (B,T,D)
    loss = mean((x̂ - x)²)

Design decisions:
  - The decoder is fed the latent at EVERY timestep (repeat-vector) instead
    of feeding back its own outputs. Reconstruction quality is equivalent at
    these sequence lengths and backpropagation stays a clean two-pass BPTT —
    no gradient path through sampled outputs.
  - Single combined gate matrix per LSTM (W_x: D×4H, W_h: H×4H, gate order
    i,f,g,o) — one matmul per step instead of four.
  - Forget-gate bias initialised to +1 (standard trick: early training keeps
    the cell state alive so long-range gradients survive).
  - Global gradient-norm clipping (config.clip_norm) — BPTT on saturating
    gates occasionally spikes; clipping keeps Adam trajectories stable.
  - Determinism: all randomness flows from ``np.random.default_rng(seed)``;
    same seed + same data + same batch order → bit-identical weights.
  - numpy is imported lazily inside methods so importing this module (and
    the whole package) succeeds on a Python without numpy installed.
"""

import math
from typing import Any

from app.services.analytics.ml.lstm.config import LSTMConfig

# Parameter names — the persistence contract for get_weights()/set_weights().
PARAM_NAMES: tuple[str, ...] = (
    "enc_Wx", "enc_Wh", "enc_b",      # encoder LSTM
    "W_lat", "b_lat",                 # h_T → latent projection
    "dec_Wx", "dec_Wh", "dec_b",      # decoder LSTM (input = repeated latent)
    "W_out", "b_out",                 # decoder hidden → feature reconstruction
)

_ADAM_BETA1 = 0.9
_ADAM_BETA2 = 0.999
_ADAM_EPS = 1e-8


def _sigmoid(z: Any) -> Any:
    import numpy as np

    # Clipped for numerical safety on extreme pre-activations.
    return 1.0 / (1.0 + np.exp(-np.clip(z, -60.0, 60.0)))


def _lstm_forward(x: Any, Wx: Any, Wh: Any, b: Any) -> tuple[Any, list[tuple]]:
    """Run one LSTM layer over a batch of sequences.

    x: (B, T, D) → hidden states hs: (B, T, H) + per-step caches for BPTT.
    """
    import numpy as np

    B, T, _ = x.shape
    H = Wh.shape[0]
    h = np.zeros((B, H))
    c = np.zeros((B, H))
    hs = np.zeros((B, T, H))
    caches: list[tuple] = []
    for t in range(T):
        xt = x[:, t, :]
        z = xt @ Wx + h @ Wh + b
        i = _sigmoid(z[:, :H])
        f = _sigmoid(z[:, H:2 * H])
        g = np.tanh(z[:, 2 * H:3 * H])
        o = _sigmoid(z[:, 3 * H:])
        c_prev = c
        h_prev = h
        c = f * c_prev + i * g
        tc = np.tanh(c)
        h = o * tc
        hs[:, t, :] = h
        caches.append((xt, h_prev, c_prev, i, f, g, o, tc))
    return hs, caches


def _lstm_backward(
    dhs: Any, caches: list[tuple], Wx: Any, Wh: Any
) -> tuple[Any, Any, Any, Any]:
    """BPTT for one LSTM layer.

    dhs: (B, T, H) external gradient on every hidden state (zeros where a
    step's output is unused). Returns (dx, dWx, dWh, db).
    """
    import numpy as np

    B, T, H = dhs.shape
    D = Wx.shape[0]
    dWx = np.zeros_like(Wx)
    dWh = np.zeros_like(Wh)
    db = np.zeros(4 * H)
    dx = np.zeros((B, T, D))
    dh_next = np.zeros((B, H))
    dc_next = np.zeros((B, H))
    for t in range(T - 1, -1, -1):
        xt, h_prev, c_prev, i, f, g, o, tc = caches[t]
        dh = dhs[:, t, :] + dh_next
        do = dh * tc
        dc = dc_next + dh * o * (1.0 - tc * tc)
        di = dc * g
        df = dc * c_prev
        dg = dc * i
        dz = np.concatenate(
            [
                di * i * (1.0 - i),
                df * f * (1.0 - f),
                dg * (1.0 - g * g),
                do * o * (1.0 - o),
            ],
            axis=1,
        )
        dWx += xt.T @ dz
        dWh += h_prev.T @ dz
        db += dz.sum(axis=0)
        dx[:, t, :] = dz @ Wx.T
        dh_next = dz @ Wh.T
        dc_next = dc * f
    return dx, dWx, dWh, db


class LSTMAutoencoder:
    """Sequence autoencoder; anomaly signal = per-window reconstruction MSE.

    Trained on NORMAL windows only (one-class regime, like every model in
    ml/models.py): it learns to compress ordinary temporal patterns, so a
    window whose dynamics it has never seen reconstructs badly.
    """

    def __init__(self, n_features: int, config: LSTMConfig | None = None):
        if n_features < 1:
            raise ValueError(f"n_features doit être >= 1 (reçu {n_features})")
        self.n_features = n_features
        self.config = config or LSTMConfig()
        self._p: dict[str, Any] | None = None       # parameters (lazy numpy init)
        self._adam_m: dict[str, Any] | None = None  # Adam first moments
        self._adam_v: dict[str, Any] | None = None  # Adam second moments
        self._adam_t = 0                            # Adam timestep

    # ── Parameters ──

    def _ensure_params(self) -> dict[str, Any]:
        if self._p is None:
            import numpy as np

            rng = np.random.default_rng(self.config.seed)
            D, H, L = self.n_features, self.config.hidden_size, self.config.latent_size

            def uniform(shape: tuple[int, ...], fan_in: int) -> Any:
                k = 1.0 / math.sqrt(fan_in)
                return rng.uniform(-k, k, size=shape)

            p: dict[str, Any] = {
                "enc_Wx": uniform((D, 4 * H), D),
                "enc_Wh": uniform((H, 4 * H), H),
                "enc_b": np.zeros(4 * H),
                "W_lat": uniform((H, L), H),
                "b_lat": np.zeros(L),
                "dec_Wx": uniform((L, 4 * H), L),
                "dec_Wh": uniform((H, 4 * H), H),
                "dec_b": np.zeros(4 * H),
                "W_out": uniform((H, D), H),
                "b_out": np.zeros(D),
            }
            # Forget-gate bias +1 keeps early cell states alive.
            p["enc_b"][H:2 * H] = 1.0
            p["dec_b"][H:2 * H] = 1.0
            self._p = p
        return self._p

    def get_weights(self) -> dict[str, Any]:
        """Copies of all parameters — the persistence payload."""
        p = self._ensure_params()
        return {name: p[name].copy() for name in PARAM_NAMES}

    def set_weights(self, weights: dict[str, Any]) -> None:
        import numpy as np

        missing = [n for n in PARAM_NAMES if n not in weights]
        if missing:
            raise ValueError(f"LSTMAutoencoder: poids manquants {missing}")
        self._p = {name: np.asarray(weights[name], dtype=float).copy() for name in PARAM_NAMES}
        # Optimiser state belongs to a training run, not to loaded weights.
        self._adam_m = None
        self._adam_v = None
        self._adam_t = 0

    # ── Forward / scoring ──

    def _forward(self, x: Any) -> tuple[Any, tuple]:
        import numpy as np

        p = self._ensure_params()
        T = x.shape[1]
        hs_enc, cache_enc = _lstm_forward(x, p["enc_Wx"], p["enc_Wh"], p["enc_b"])
        h_last = hs_enc[:, -1, :]
        latent = h_last @ p["W_lat"] + p["b_lat"]
        dec_in = np.repeat(latent[:, None, :], T, axis=1)
        hs_dec, cache_dec = _lstm_forward(dec_in, p["dec_Wx"], p["dec_Wh"], p["dec_b"])
        y = hs_dec @ p["W_out"] + p["b_out"]
        return y, (x, hs_enc, cache_enc, h_last, hs_dec, cache_dec)

    def reconstruct(self, x: Any) -> Any:
        """x̂ for a batch of normalised windows (B, T, D)."""
        import numpy as np

        y, _ = self._forward(np.asarray(x, dtype=float))
        return y

    def errors(self, x: Any) -> Any:
        """Per-window MSE reconstruction error — the raw anomaly signal."""
        import numpy as np

        xa = np.asarray(x, dtype=float)
        y, _ = self._forward(xa)
        return ((y - xa) ** 2).mean(axis=(1, 2))

    # ── Backward / training ──

    def loss_and_grads(self, x: Any) -> tuple[float, dict[str, Any]]:
        """Mean MSE over the batch + gradients for every parameter."""
        import numpy as np

        p = self._ensure_params()
        xa = np.asarray(x, dtype=float)
        y, cache = self._forward(xa)
        _, hs_enc, cache_enc, h_last, hs_dec, cache_dec = cache

        diff = y - xa
        loss = float((diff ** 2).mean())
        dy = 2.0 * diff / diff.size

        grads: dict[str, Any] = {}
        grads["W_out"] = np.einsum("bth,btd->hd", hs_dec, dy)
        grads["b_out"] = dy.sum(axis=(0, 1))
        dhs_dec = dy @ p["W_out"].T

        d_dec_in, grads["dec_Wx"], grads["dec_Wh"], grads["dec_b"] = _lstm_backward(
            dhs_dec, cache_dec, p["dec_Wx"], p["dec_Wh"]
        )
        # The latent feeds every decoder step — gradients accumulate over T.
        dlatent = d_dec_in.sum(axis=1)
        grads["W_lat"] = h_last.T @ dlatent
        grads["b_lat"] = dlatent.sum(axis=0)
        dh_last = dlatent @ p["W_lat"].T

        dhs_enc = np.zeros_like(hs_enc)
        dhs_enc[:, -1, :] = dh_last
        _, grads["enc_Wx"], grads["enc_Wh"], grads["enc_b"] = _lstm_backward(
            dhs_enc, cache_enc, p["enc_Wx"], p["enc_Wh"]
        )
        return loss, grads

    def train_batch(self, x: Any) -> float:
        """One Adam step on a batch of normalised windows; returns batch loss."""
        import numpy as np

        p = self._ensure_params()
        loss, grads = self.loss_and_grads(x)

        # Global gradient-norm clipping.
        total_sq = sum(float((g ** 2).sum()) for g in grads.values())
        norm = math.sqrt(total_sq)
        if norm > self.config.clip_norm > 0:
            scale = self.config.clip_norm / norm
            grads = {k: g * scale for k, g in grads.items()}

        if self._adam_m is None or self._adam_v is None:
            self._adam_m = {k: np.zeros_like(v) for k, v in p.items()}
            self._adam_v = {k: np.zeros_like(v) for k, v in p.items()}
        self._adam_t += 1
        t = self._adam_t
        lr = self.config.learning_rate
        for name in PARAM_NAMES:
            g = grads[name]
            m = self._adam_m[name] = _ADAM_BETA1 * self._adam_m[name] + (1 - _ADAM_BETA1) * g
            v = self._adam_v[name] = _ADAM_BETA2 * self._adam_v[name] + (1 - _ADAM_BETA2) * (g * g)
            m_hat = m / (1 - _ADAM_BETA1 ** t)
            v_hat = v / (1 - _ADAM_BETA2 ** t)
            p[name] = p[name] - lr * m_hat / (np.sqrt(v_hat) + _ADAM_EPS)
        self._p = p
        return loss


__all__ = ["LSTMAutoencoder", "PARAM_NAMES"]
