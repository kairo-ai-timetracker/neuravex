"""
Which entries tend to lose: a small logistic regression over the features at
entry (features.py), trained on closed trades — from replaying history and from
the account's own simulated trades. In the agent it can only HOLD BACK an entry
whose chance of winning is below the threshold, never add risk.

Deliberately simple: a few dozen trades a month is far too little for anything
bigger, and every model is only switched on after it helped on trades it was
not trained on (see choose_threshold and tuner.py).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Trade:
    features: dict[str, float]
    pnl: float
    weight: float = 1.0


def _matrix(names: list[str], trades: list[Trade]) -> np.ndarray:
    return np.array([[t.features.get(n, 0.0) for n in names] for t in trades], dtype=float)


def train(trades: list[Trade], l2: float = 1.0, steps: int = 2000, rate: float = 0.1) -> dict:
    """Coefficients as a JSON-ready dict."""
    names = sorted({n for t in trades for n in t.features})
    x = _matrix(names, trades)
    y = np.array([1.0 if t.pnl > 0 else 0.0 for t in trades])
    w = np.array([t.weight for t in trades])
    mean, std = x.mean(axis=0), x.std(axis=0)
    std[std == 0] = 1.0
    z = (x - mean) / std
    coef, bias = np.zeros(len(names)), 0.0
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(z @ coef + bias)))
        error = (p - y) * w
        coef -= rate * (z.T @ error / w.sum() + l2 * coef / len(trades))
        bias -= rate * error.sum() / w.sum()
    return {"names": names, "mean": mean.tolist(), "std": std.tolist(), "coef": coef.tolist(), "bias": float(bias)}


def win_probability(model: dict, features: dict[str, float]) -> float:
    z = (np.array([features.get(n, 0.0) for n in model["names"]]) - model["mean"]) / np.array(model["std"])
    return float(1 / (1 + np.exp(-(z @ np.array(model["coef"]) + model["bias"]))))


@dataclass
class FilterResult:
    threshold: float
    kept: int
    total: int
    pnl_all: float
    pnl_kept: float

    @property
    def gain(self) -> float:
        return self.pnl_kept - self.pnl_all


def apply_filter(model: dict, trades: list[Trade], threshold: float) -> FilterResult:
    kept = [t for t in trades if win_probability(model, t.features) >= threshold]
    return FilterResult(threshold, len(kept), len(trades), sum(t.pnl for t in trades), sum(t.pnl for t in kept))


MIN_KEPT_SHARE = 0.4


def choose_threshold(model: dict, trades: list[Trade]) -> FilterResult | None:
    """The threshold that would have helped most on these trades while still
    keeping at least MIN_KEPT_SHARE of them; None if no threshold helps."""
    best = None
    for threshold in np.arange(0.25, 0.65, 0.05):
        result = apply_filter(model, trades, round(float(threshold), 2))
        if result.kept < MIN_KEPT_SHARE * result.total or result.gain <= 0:
            continue
        if best is None or result.gain > best.gain:
            best = result
    return best
