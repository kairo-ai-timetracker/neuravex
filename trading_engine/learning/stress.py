"""
Stress test on old crashes: how would the bot's current rules have come
through the big market falls of the past, compared with just holding?

Hourly prices only go back ~2 years, so the crashes are replayed on DAILY
candles (replay.py, timeframe "1d"), through the same agent and rules. That
is a slower version of the bot (an EMA200 is 200 days here, not 200 x 4 hours),
so read the numbers as "does it get out of the way of a crash, and how deep
does it fall" — not as what the 4-hour bot would have earned exactly.

Nothing is changed by this: the results are reported (logged and kept as
learning events), so a rule that only looks good on the last two years but
would have been hurt badly in a crash stands out.
"""
from __future__ import annotations

from dataclasses import dataclass

from trading_engine.learning.replay import replay, replay_args

# (name, start, end) per market — the falls and the months around them.
CRASHES: dict[str, list[tuple[str, str, str]]] = {
    "stocks": [
        ("Financial crisis 2008", "2007-10-01", "2009-06-30"),
        ("Euro crisis 2011", "2011-05-01", "2011-12-31"),
        ("Covid crash 2020", "2020-02-01", "2020-06-30"),
        ("Bear market 2022", "2022-01-01", "2022-12-31"),
    ],
    "metals": [
        ("Financial crisis 2008", "2008-03-01", "2009-03-31"),
        ("Gold crash 2013", "2013-01-01", "2013-12-31"),
        ("Covid crash 2020", "2020-02-01", "2020-06-30"),
        ("Rate hikes 2022", "2022-03-01", "2022-11-30"),
    ],
    "crypto": [
        ("Crypto winter 2018", "2018-01-01", "2018-12-31"),
        ("Covid crash 2020", "2020-02-01", "2020-06-30"),
        ("Crash May 2021", "2021-04-15", "2021-07-31"),
        ("LUNA / FTX 2022", "2022-04-01", "2022-12-31"),
    ],
}


@dataclass
class CrashResult:
    name: str
    bot_return: float
    bot_drawdown: float
    hold_return: float | None
    trades: int
    symbols: int


async def stress_test(*, market: str, symbols: list[str], params: dict, equity: float,
                      floor: float | None, cache_dir: str | None = None) -> list[CrashResult]:
    results = []
    for name, start, end in CRASHES.get(market, []):
        args = replay_args(
            start=start, end=end, market=market, symbols=symbols, timeframe="1d", step_minutes=24 * 60,
            equity=equity, floor=floor or 0.0, legacy_regime=True, supervisor=True,
            real_costs=market == "crypto", cache_dir=cache_dir, agent_overrides=params,
        )
        try:
            r = await replay(args)
        except Exception as e:  # noqa: BLE001 — a period without data must not stop the others
            print(f"  stress test {market} {name}: skipped ({type(e).__name__}: {e})")
            continue
        if not r["pnl_by_symbol"]:
            continue  # none of the symbols existed yet
        hold = r["buy_hold_basket_pct"]
        results.append(CrashResult(name, float(r["return_pct"]), float(r["max_drawdown_pct"]),
                                   None if hold is None else float(hold), int(r["closed_trades"]),
                                   len(r["pnl_by_symbol"])))
    return results


def summary(results: list[CrashResult]) -> str:
    if not results:
        return "Stress test on old crashes: no data for this market."
    parts = [
        f"{r.name}: bot {r.bot_return:+.1f}% (deepest drop {r.bot_drawdown:.1f}%, {r.trades} trades), "
        f"just holding {'n/a' if r.hold_return is None else f'{r.hold_return:+.1f}%'}"
        for r in results
    ]
    return "Stress test on old crashes (daily candles): " + "; ".join(parts) + "."
