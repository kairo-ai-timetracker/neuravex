"""
Going short in the simulation (added December 2026 at the user's request).

The bot can only buy. A short is modelled as buying an "inverse" instrument,
SOLDOWN/USDC next to SOL/USDC, whose price is SCALE / the real price: when SOL
falls, SOLDOWN rises. All the buy logic (trend filter, breadth, stops) then
works unchanged for shorts, in the live simulation and in the replays alike.

Close to a real short (a perpetual future): a 10% fall gives +11.1% here
instead of +10%, a 10% rise -9.1% instead of -10%. The extra cost in
route_costs (INVERSE_EXTRA_COST) stands for the funding a short pays.
Simulation only: the wallet can't short.
"""
from __future__ import annotations

import numpy as np

from trading_engine.execution.exchange_interface import Candle

SUFFIX = "DOWN"
# Markets whose simulation may go short. Only switched on for a market after
# the replays and the old crashes showed it helps (see learning_journal).
SHORT_MARKETS: set[str] = {"crypto"}  # the user's choice, 2026-12-22, after the replays
SCALE = 1_000_000.0


def is_inverse(symbol: str) -> bool:
    base = symbol.partition("/")[0]
    return base.endswith(SUFFIX) and len(base) > len(SUFFIX)


def underlying(symbol: str) -> str:
    base, _, quote = symbol.partition("/")
    return f"{base[:-len(SUFFIX)]}/{quote}"


def inverse_of(symbol: str) -> str:
    base, _, quote = symbol.partition("/")
    return f"{base}{SUFFIX}/{quote}"


def with_inverse(symbols: list[str]) -> list[str]:
    """The symbols plus a short instrument for each."""
    plain = [s for s in symbols if not is_inverse(s)]
    return list(dict.fromkeys(plain + [inverse_of(s) for s in plain]))


def display_name(asset: str) -> str:
    """SOLDOWN -> "short SOL", for messages to the user."""
    return f"short {asset[:-len(SUFFIX)]}" if is_inverse(f"{asset}/X") else asset


def invert_candles(candles: list[Candle]) -> list[Candle]:
    return [
        Candle(open_time=c.open_time, open=SCALE / c.open, high=SCALE / c.low, low=SCALE / c.high,
               close=SCALE / c.close, volume=c.volume)
        for c in candles
        if min(c.open, c.high, c.low, c.close) > 0
    ]


def invert_rows(rows: np.ndarray) -> np.ndarray:
    """[[t, open, high, low, close, volume], ...] of the real price -> of the inverse."""
    if not len(rows):
        return rows
    rows = rows[(rows[:, 1:5] > 0).all(axis=1)]
    out = rows.copy()
    out[:, 1] = SCALE / rows[:, 1]
    out[:, 2] = SCALE / rows[:, 3]
    out[:, 3] = SCALE / rows[:, 2]
    out[:, 4] = SCALE / rows[:, 4]
    return out


class InverseAwareMarketData:
    """Wraps a market-data source: an inverse symbol gets its underlying's
    candles, inverted."""

    def __init__(self, inner):
        self.inner = inner

    async def get_candles(self, symbol: str, timeframe: str, limit: int = 300) -> list[Candle]:
        if is_inverse(symbol):
            return invert_candles(await self.inner.get_candles(underlying(symbol), timeframe, limit))
        return await self.inner.get_candles(symbol, timeframe, limit)
