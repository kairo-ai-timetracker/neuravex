"""
The situation at a LONG entry, as plain numbers: what the trade model
(trade_model.py) learns from. Only closed candles, so the same entry gives the
same numbers in the replay and in production.
"""
from __future__ import annotations

import numpy as np

from trading_engine.regime.regime_detector import MarketRegime, RegimeReading
from trading_engine.signals.indicators import atr, ema, rsi
from trading_engine.strategies.base import OHLCV


def _clip(value: float, limit: float) -> float:
    return float(np.clip(value, -limit, limit)) if np.isfinite(value) else 0.0


def entry_features(data: OHLCV, regime: RegimeReading, confidence: float, strategies: list[str]) -> dict[str, float]:
    close, volume = data.close, data.volume
    last = float(close[-1])
    features = {
        "trend_200": _clip(last / ema(close, min(200, len(close)))[-1] - 1, 1.0),
        "trend_50": _clip(last / ema(close, 50)[-1] - 1, 1.0),
        "return_20": _clip(last / close[-21] - 1, 1.0),
        "atr_pct": _clip(atr(data.high, data.low, close)[-1] / last, 1.0),
        "rsi": _clip((rsi(close)[-1] - 50) / 50, 1.0),
        "volume_ratio": _clip(volume[-1] / np.mean(volume[-20:]) - 1 if np.mean(volume[-20:]) > 0 else 0.0, 5.0),
        "drawdown": _clip(regime.drawdown_from_high, 1.0),
        "confidence": float(confidence),
        "agreeing": float(len(strategies)),
    }
    for value in MarketRegime:
        features[f"regime_{value.value}"] = float(regime.market_regime == value)
    for name in strategies:
        features[f"strategy_{name}"] = 1.0
    return features
