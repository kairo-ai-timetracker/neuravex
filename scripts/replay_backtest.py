"""
Replays historical Coinbase market data through the REAL NeuravexAgent +
PaperExchange, the way the simulation account runs in production: a tick
every few minutes on 1h candles (including the still-forming current hour
the live feed returns), followed by the per-position exit sweep.

Two modes, so a change can be judged against what was running before:

  --mode old  reproduces the behaviour before 2026-10-08:
              strategies see the forming candle, 0.1% cost estimate,
              no stop-loss, take-profit on GROSS profit, take-profit
              sells don't count for the cooldown, no strategy learning,
              no daily-loss stop, circuit breaker halts without flattening.
  --mode new  the current code paths (closed candles, one trade per
              candle, 0.3% costs, ATR stop-loss, net take-profit, learning,
              flatten on floor/drawdown).

Usage (from the repo root):
  python scripts/replay_backtest.py --start 2026-09-26T12:00 --end 2026-10-08T06:35 --mode old
  python scripts/replay_backtest.py --start 2026-09-26T12:00 --end 2026-10-08T06:35 --mode new --take-profit 30

Candles are cached under data/replay_cache/. Results are approximate: ticks
are every --step-minutes (production ticks every minute), and fills use the
last 5-minute close plus PaperExchange's fee/slippage model.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from trading_engine.execution.market_universe import symbols_for  # noqa: E402
from trading_engine.learning.replay import DEFAULT_SYMBOLS, replay  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True, help="UTC, e.g. 2026-09-26T12:00")
    ap.add_argument("--end", required=True)
    ap.add_argument("--mode", choices=["old", "new"], default="new")
    ap.add_argument("--take-profit", type=float, default=5.0, help="per-trade target in USDC; 0 = none")
    ap.add_argument("--equity", type=float, default=11_403.03)
    ap.add_argument("--floor", type=float, default=9000.0)
    ap.add_argument("--step-minutes", type=int, default=5)
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    ap.add_argument("--no-circuit-breaker", action="store_true", help="judge the strategy without the drawdown/floor halt")
    ap.add_argument("--curve-csv")
    ap.add_argument("--timeframe", choices=["1h", "4h"], default="1h")
    ap.add_argument("--min-agree", type=int, default=1, help="strategies that must agree on an entry")
    ap.add_argument("--entry-regimes", nargs="+", help="e.g. BULL STRONG_BULL")
    ap.add_argument("--label", help="free text echoed in the result")
    ap.add_argument("--real-costs", action="store_true", help="measured on-chain cost per coin")
    ap.add_argument("--market", choices=["crypto", "metals", "stocks"], default="crypto")
    ap.add_argument("--exit-ema", type=int, help="sell signals only close below this EMA")
    ap.add_argument("--supervisor", action="store_true", help="feedback layer: stake and strategy gate")
    ap.add_argument("--legacy-regime", action="store_true", help="old 1h volatility/crash assumptions on any timeframe")
    ap.add_argument("--trend-ema", type=int, help="new positions only above this EMA")
    ap.add_argument("--breadth", type=float, help="new positions only if this share of symbols is above --trend-ema")
    ap.add_argument("--stop-atr", type=float, default=1.5, help="stop distance in ATRs")
    args = ap.parse_args()
    if args.market != "crypto" and args.symbols == DEFAULT_SYMBOLS:
        args.symbols = symbols_for(args.market)
    args.take_profit = args.take_profit or None
    print(json.dumps(asyncio.run(replay(args)), indent=2))


if __name__ == "__main__":
    main()
