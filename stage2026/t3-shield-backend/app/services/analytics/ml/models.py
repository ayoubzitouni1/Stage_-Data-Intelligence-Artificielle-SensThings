"""The four anomaly model wrappers. Each is a thin MLModel subclass — the
shared fit/score/calibration/persistence logic lives in base.MLModel.

Training regime: one-class / novelty detection — train on NORMAL data only
(dataset rows with no rule label). The models learn the envelope of normal
behaviour; anything outside scores high.
"""

from app.services.analytics.ml.base import MLModel


class IsolationForestModel(MLModel):
    """Isolation Forest — robust default: fast, handles mixed scales,
    no distance assumption. Start here."""

    name = "isolation_forest"

    def __init__(self, n_estimators: int = 200, contamination: str | float = "auto", random_state: int = 42):
        super().__init__()
        self.params = {"n_estimators": n_estimators, "contamination": contamination, "random_state": random_state}

    def _build(self):
        from sklearn.ensemble import IsolationForest

        return IsolationForest(**self.params)


class LocalOutlierFactorModel(MLModel):
    """LOF in novelty mode — density-based; catches points that are normal
    globally but abnormal relative to their local neighbourhood."""

    name = "lof"

    def __init__(self, n_neighbors: int = 20):
        super().__init__()
        self.params = {"n_neighbors": n_neighbors, "novelty": True}

    def _build(self):
        from sklearn.neighbors import LocalOutlierFactor

        return LocalOutlierFactor(**self.params)


class OneClassSVMModel(MLModel):
    """One-Class SVM — kernel envelope of normality. Sensitive to nu/gamma;
    slower on big datasets, but a strong reference model."""

    name = "ocsvm"

    def __init__(self, nu: float = 0.05, gamma: str | float = "scale"):
        super().__init__()
        self.params = {"nu": nu, "gamma": gamma, "kernel": "rbf"}

    def _build(self):
        from sklearn.svm import OneClassSVM

        return OneClassSVM(**self.params)


class AutoEncoderModel(MLModel):
    """Auto-encoder via MLPRegressor trained to reconstruct its input
    (X → X). Anomaly score = reconstruction error: the network only learns
    to compress NORMAL patterns, so abnormal ones reconstruct badly.

    sklearn-only approximation of a deep AE — swap _build/_raw_scores for a
    PyTorch/Keras implementation later without touching anything else.
    """

    name = "autoencoder"

    def __init__(self, hidden: tuple = (16, 8, 16), max_iter: int = 500, random_state: int = 42):
        super().__init__()
        self.params = {
            "hidden_layer_sizes": hidden,
            "activation": "relu",
            "solver": "adam",
            "max_iter": max_iter,
            "random_state": random_state,
        }

    def _build(self):
        from sklearn.neural_network import MLPRegressor

        return MLPRegressor(**self.params)

    def _fit_pipeline(self, X) -> None:
        # Reconstruction objective: scale X, then learn Xs → Xs.
        scaler = self._pipeline.named_steps["scaler"]
        Xs = scaler.fit_transform(X)
        self._pipeline.named_steps["model"].fit(Xs, Xs)

    def _raw_scores(self, X) -> list[float]:
        scaler = self._pipeline.named_steps["scaler"]
        model = self._pipeline.named_steps["model"]
        Xs = scaler.transform(X)
        recon = model.predict(Xs)
        return [
            float(sum((a - b) ** 2 for a, b in zip(row, rec)) / len(row))
            for row, rec in zip(Xs, recon)
        ]
