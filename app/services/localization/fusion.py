"""Sensor fusion — weighted least-squares multilateration over UWB/BLE/RSSI.

Strategy: convert every radio reading to (anchor, estimated distance, sigma),
then solve one weighted linear least-squares problem where each technology
votes with weight 1/sigma² — UWB (sigma 0.3 m) naturally dominates BLE (2 m)
and RSSI (4 m) without any if/else per source. Geometry over deep learning:
with known anchors, multilateration is exact, auditable and needs no
training data.

IMU is deliberately NOT fused here — this engine is stateless (one frame in,
one fix out). Dead reckoning between radio fixes needs time, so it lives in
positioning.DefaultLocalizationEngine.
"""

import math

from app.services.localization.models import (
    AnchorDef,
    FusedFix,
    LocalizationConfig,
    RadioReading,
    SensorFrame,
)


def rssi_to_distance_m(
    rssi_dbm: float, tx_power_dbm_at_1m: float, path_loss_exponent: float
) -> float:
    """Invert the log-distance path-loss model: d = 10^((P₁ₘ − RSSI)/(10·n))."""
    return 10 ** ((tx_power_dbm_at_1m - rssi_dbm) / (10.0 * path_loss_exponent))


class WeightedFusionEngine:
    """SensorFusionEngine implementation (see interfaces.py)."""

    def __init__(self, config: LocalizationConfig | None = None):
        self.config = config or LocalizationConfig()

    # ── Reading → (anchor, distance, sigma) ──

    def _ranges(
        self, frame: SensorFrame, anchors: dict[str, AnchorDef]
    ) -> list[tuple[AnchorDef, float, float]]:
        cfg = self.config
        out: list[tuple[AnchorDef, float, float]] = []
        for r in frame.radio:
            anchor = anchors.get(r.anchor_id)
            if anchor is None:
                continue
            d, sigma = self._range_of(r)
            if d is None:
                continue
            # Optional link quality scales the sigma up as quality drops.
            if r.quality is not None and r.quality < 1.0:
                sigma /= max(r.quality, 0.1)
            out.append((anchor, max(d, 0.05), max(sigma, 1e-3)))
        return out

    def _range_of(self, r: RadioReading) -> tuple[float | None, float]:
        cfg = self.config
        sigma = cfg.sigma_m.get(r.source, 4.0)
        if r.distance_m is not None:
            return r.distance_m, sigma
        if r.rssi_dbm is not None:
            d = rssi_to_distance_m(r.rssi_dbm, cfg.tx_power_dbm_at_1m, cfg.path_loss_exponent)
            # Path-loss error grows with distance — inflate sigma proportionally.
            return d, sigma * max(1.0, d / 5.0)
        return None, sigma

    # ── Fix ──

    def fuse(self, frame: SensorFrame, anchors: list[AnchorDef]) -> FusedFix | None:
        anchor_map = {a.id: a for a in anchors}
        ranges = self._ranges(frame, anchor_map)
        if len(ranges) < self.config.min_anchors:
            return None

        # Reference anchor = most trusted range (smallest sigma): linearizing
        # against the best measurement keeps its information in every row.
        ranges.sort(key=lambda t: t[2])
        (a0, d0, _s0), rest = ranges[0], ranges[1:]

        # Each row i:  2(xi−x0)·x + 2(yi−y0)·y = d0² − di² + xi²+yi² − x0²−y0²
        # solved by weighted normal equations (2×2).
        sxx = sxy = syy = bx = by = 0.0
        for a, d, s in rest:
            w = 1.0 / (s * s)
            gx = 2.0 * (a.x - a0.x)
            gy = 2.0 * (a.y - a0.y)
            rhs = d0 * d0 - d * d + a.x * a.x + a.y * a.y - a0.x * a0.x - a0.y * a0.y
            sxx += w * gx * gx
            sxy += w * gx * gy
            syy += w * gy * gy
            bx += w * gx * rhs
            by += w * gy * rhs

        det = sxx * syy - sxy * sxy
        if abs(det) < 1e-9:  # collinear anchors — no unique planar solution
            return None
        x = (syy * bx - sxy * by) / det
        y = (sxx * by - sxy * bx) / det

        # Weighted RMS of range residuals — the honesty metric of the fix.
        wsum = rsum = 0.0
        for a, d, s in ranges:
            w = 1.0 / (s * s)
            resid = math.hypot(x - a.x, y - a.y) - d
            wsum += w
            rsum += w * resid * resid
        residual = (rsum / wsum) ** 0.5 if wsum > 0 else 0.0

        best_sigma = ranges[0][2]
        error = max(best_sigma, residual)
        sources = sorted({r.source for r in frame.radio if r.anchor_id in anchor_map})
        # Confidence: full house of anchors with residuals within the best
        # sigma → high; degrade with residual growth and anchor scarcity.
        confidence = max(0.0, min(1.0, (1.0 - error / 6.0))) * min(1.0, len(ranges) / 4.0)

        return FusedFix(
            x=x,
            y=y,
            error_m=error,
            confidence=confidence,
            sources=sources,
            n_anchors=len(ranges),
            residual_m=residual,
        )
