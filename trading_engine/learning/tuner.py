"""
The nightly learning. For one market it replays the last year (replay.py) with
the current rules and with a few variants of ONE rule (the rules take turns,
night by night), and trains the trade model (trade_model.py) on the trades.

Nothing changes unless it held up on data it was not chosen on: the year is
split into a TRAINING part and the last VALIDATION_DAYS. A variant is adopted
only if it did at least as well on the training part AND clearly better on the
validation part, without a deeper drop there — and if it also held up in the
big crashes of the past (stress.py, crash_check). The trade model is trained on the
training part and only switched on if it would have helped on the validation
part. Results go into LearningOutcome.events, which the app shows.

This is learning by testing, not a promise of profit: the last year may not
look like the next one, and a rule that won by luck can still slip through.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from trading_engine.learning.replay import replay, replay_args
from trading_engine.learning.stress import CrashResult, stress_test
from trading_engine.learning.trade_model import Trade, apply_filter, choose_threshold, train

# 1.5 years: Yahoo keeps ~2 years of hourly bars, and the indicators need ~160 days before that.
HISTORY_DAYS = 540
VALIDATION_DAYS = 60
# Percentage points a variant must beat the current rules by on the validation part.
MIN_IMPROVEMENT = 1.0
# ... and how much deeper its worst drop there may be.
MAX_EXTRA_DRAWDOWN = 2.0
# A variant that passed the above must also not do clearly worse in the old
# crashes (stress.py): on average across them by more than this many points ...
CRASH_MAX_WORSE = 1.0
# ... nor fall deeper in its worst crash by more than this.
CRASH_MAX_EXTRA_DRAWDOWN = 2.0
# A winner may not be worse than the current rules in either half of the
# validation part by more than this: one lucky stretch is not enough
# (a single validation window is weak evidence, see learning_journal 2026-12-17).
HALF_TOLERANCE = 0.25
MIN_TRAINING_TRADES = 30
MIN_VALIDATION_TRADES = 8
LIVE_TRADE_WEIGHT = 2.0

# Each rule and the values it may take (AgentConfig fields).
CHOICES: dict[str, list] = {
    "stop_atr_multiple": [1.5, 2.0, 3.0, 4.0],
    "entry_trend_ema": [None, 100, 200],
    "entry_min_breadth": [None, 0.5],
    "min_agreeing_strategies": [1, 2],
    "signal_exit_ema": [None, 20, 50],
    "trailing_atr_multiple": [None, 2.0, 3.0],
    # Automatic profit target in percent (tested 2026-12-24: worse in every
    # market, so it starts off; the nightly learning can switch it on).
    "take_profit_pct": [None, 3.0, 6.0],
}
PARAMETERS = list(CHOICES)

# Where each market starts (chosen by hand in November 2026, see backend tasks.py).
STARTING_RULES: dict[str, dict] = {
    "crypto": {"stop_atr_multiple": 3.0, "entry_trend_ema": 200, "entry_min_breadth": 0.5,
               "min_agreeing_strategies": 1, "signal_exit_ema": 20, "trailing_atr_multiple": None, "take_profit_pct": None},
    # Trailing stop 2.0 for stocks since 2026-12-24: better on the past 540 days
    # (-1.0% / -0.0% vs -4.5% / -1.5%) and in the old crashes (-5.3% vs -6.0%
    # on average, deepest drop 15.6% vs 18.3%). Not for crypto and metals:
    # worse there (learning_journal 2026-12-24).
    "stocks": {"stop_atr_multiple": 3.0, "entry_trend_ema": 200, "entry_min_breadth": 0.5,
               "min_agreeing_strategies": 1, "signal_exit_ema": 20, "trailing_atr_multiple": 2.0, "take_profit_pct": None},
    "metals": {"stop_atr_multiple": 1.5, "entry_trend_ema": None, "entry_min_breadth": None,
               "min_agreeing_strategies": 1, "signal_exit_ema": 20, "trailing_atr_multiple": None, "take_profit_pct": None},
}


def describe(params: dict) -> str:
    trend = params.get("entry_trend_ema")
    parts = [f"stop {params.get('stop_atr_multiple')}x ATR"]
    parts.append(f"buys only above EMA{trend}" if trend else "no trend filter")
    if trend and params.get("entry_min_breadth"):
        parts.append(f"needs {params['entry_min_breadth']:.0%} of the market rising")
    if params.get("min_agreeing_strategies", 1) > 1:
        parts.append(f"{params['min_agreeing_strategies']} strategies must agree")
    exit_ema = params.get("signal_exit_ema")
    parts.append(f"sells on signal below EMA{exit_ema}" if exit_ema else "sells on any sell signal")
    if params.get("take_profit_pct"):
        parts.append(f"takes profit at +{params['take_profit_pct']}%")
    if params.get("trailing_atr_multiple"):
        parts.append(f"stop follows the price up ({params['trailing_atr_multiple']}x ATR)")
    return ", ".join(parts)


def variants(params: dict, name: str) -> list[dict]:
    """The current rules with `name` changed: to its neighbours for an ordered
    scale (the stop), to every other value otherwise."""
    values = CHOICES[name]
    current = params.get(name)
    if name == "stop_atr_multiple" and current in values:
        i = values.index(current)
        options = values[max(0, i - 1):i] + values[i + 1:i + 2]
    else:
        options = [v for v in values if v != current]
    return [{**params, name: v} for v in options]


@dataclass
class RunScore:
    params: dict
    train_return: float
    validation_return: float
    validation_drawdown: float
    trades: list[tuple[datetime, str, float, dict | None]]
    hold_validation: float | None = None
    # Return in the first and second half of the validation part.
    validation_halves: tuple[float, float] | None = None


def _as_datetime(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def score(params: dict, result: dict, validation_start: datetime) -> RunScore:
    curve = [(_as_datetime(t), e) for t, e in result["curve"]]
    start_equity = curve[0][1]
    split = next((i for i, (t, _) in enumerate(curve) if t >= validation_start), len(curve) - 1)
    at_split = curve[split][1]
    validation = np.array([e for _, e in curve[split:]])
    peak = np.maximum.accumulate(validation)
    middle = validation[len(validation) // 2]
    return RunScore(
        params=params,
        train_return=100 * (at_split / start_equity - 1),
        validation_return=100 * (validation[-1] / at_split - 1),
        validation_drawdown=100 * float(((peak - validation) / peak).max()),
        trades=result["trades"],
        hold_validation=result.get("buy_hold_from_pct"),
        validation_halves=(100 * (middle / at_split - 1), 100 * (validation[-1] / middle - 1)),
    )


def better(current: RunScore, other: RunScore) -> bool:
    return (
        other.train_return >= current.train_return
        and other.validation_return >= current.validation_return + MIN_IMPROVEMENT
        and other.validation_drawdown <= current.validation_drawdown + MAX_EXTRA_DRAWDOWN
        and not worse_in_a_half(current, other)
    )


def worse_in_a_half(current: RunScore, other: RunScore) -> bool:
    if current.validation_halves is None or other.validation_halves is None:
        return False
    return any(o < c - HALF_TOLERANCE for c, o in zip(current.validation_halves, other.validation_halves))


def crash_check(current: list[CrashResult], other: list[CrashResult]) -> str | None:
    """None if `other` held up in the old crashes about as well as `current`;
    otherwise the reason it did not. Only crashes both have data for count."""
    mine = {r.name: r for r in current}
    pairs = [(mine[r.name], r) for r in other if r.name in mine]
    if not pairs:
        return None
    now_avg = sum(a.bot_return for a, _ in pairs) / len(pairs)
    new_avg = sum(b.bot_return for _, b in pairs) / len(pairs)
    if new_avg < now_avg - CRASH_MAX_WORSE:
        return f"worse in old crashes: {new_avg:+.1f}% vs {now_avg:+.1f}% on average"
    now_drop = max(a.bot_drawdown for a, _ in pairs)
    new_drop = max(b.bot_drawdown for _, b in pairs)
    if new_drop > now_drop + CRASH_MAX_EXTRA_DRAWDOWN:
        return f"falls deeper in old crashes: {new_drop:.1f}% vs {now_drop:.1f}%"
    return None


@dataclass
class LearningOutcome:
    params: dict
    model: dict | None
    model_threshold: float | None
    next_parameter: int
    events: list[tuple[str, str, dict]] = field(default_factory=list)


def learn_trade_model(run: RunScore, validation_start: datetime, live_trades: list[Trade]):
    """(model, threshold, message, details); model None when it didn't help."""
    with_features = [(t, pnl, f) for t, _, pnl, f in run.trades if f]
    training = [Trade(f, pnl) for t, pnl, f in with_features if t < validation_start] + [
        Trade(t.features, t.pnl, LIVE_TRADE_WEIGHT) for t in live_trades
    ]
    validation = [Trade(f, pnl) for t, pnl, f in with_features if t >= validation_start]
    details = {"training_trades": len(training), "validation_trades": len(validation), "own_trades": len(live_trades)}
    if len(training) < MIN_TRAINING_TRADES or len(validation) < MIN_VALIDATION_TRADES:
        return None, None, (
            f"Trade model: too few trades to learn from yet ({len(training)} to learn from, "
            f"{len(validation)} to check) — not used"
        ), details
    model = train(training)
    chosen = choose_threshold(model, training)
    if chosen is None:
        return None, None, "Trade model: found no pattern in losing trades that helps — not used", details
    check = apply_filter(model, validation, chosen.threshold)
    details.update(threshold=chosen.threshold, kept=check.kept, pnl_all=round(check.pnl_all, 2),
                   pnl_kept=round(check.pnl_kept, 2))
    if check.gain <= 0:
        return None, None, (
            f"Trade model: learned a pattern, but on the last {VALIDATION_DAYS} days it would not have helped "
            f"({check.pnl_kept:+.0f} instead of {check.pnl_all:+.0f}) — not used"
        ), details
    if check.kept < 0.4 * check.total:
        return None, None, (
            f"Trade model: on the last {VALIDATION_DAYS} days it would have turned {check.pnl_all:+.0f} into "
            f"{check.pnl_kept:+.0f}, but by skipping {check.total - check.kept} of {check.total} trades — "
            f"too many to trust yet — not used"
        ), details
    return model, chosen.threshold, (
        f"Trade model: on the last {VALIDATION_DAYS} days it would have skipped {check.total - check.kept} of "
        f"{check.total} trades and turned {check.pnl_all:+.0f} into {check.pnl_kept:+.0f} — switched on"
    ), details


async def learn(
    *, market: str, symbols: list[str], params: dict, next_parameter: int, now: datetime,
    live_trades: list[Trade], equity: float, floor: float | None, cache_dir: str | None = None,
    real_costs: bool = False, weekly_report: bool = False, crash_test: bool = True,
) -> LearningOutcome:
    end = now.replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=HISTORY_DAYS)
    validation_start = end - timedelta(days=VALIDATION_DAYS)

    async def run(rules: dict) -> RunScore:
        args = replay_args(
            start=start.isoformat(), end=end.isoformat(), market=market, symbols=symbols, timeframe="4h",
            step_minutes=60, equity=equity, floor=floor or 0.0, legacy_regime=True, supervisor=True,
            real_costs=real_costs, crypto_bar=3600, cache_dir=cache_dir, keep_details=True,
            hold_from=validation_start.isoformat(), agent_overrides=rules,
        )
        return score(rules, await replay(args), validation_start)

    name = PARAMETERS[next_parameter % len(PARAMETERS)]
    current = await run(params)
    tried = [await run(v) for v in variants(params, name)]
    winners = [t for t in tried if better(current, t)]
    # Best first; the first winner that also holds up in the old crashes is taken.
    crash_notes: dict[int, str] = {}
    chosen = current
    if winners:
        async def crashes(rules: dict) -> list[CrashResult]:
            return await stress_test(market=market, symbols=symbols, params=rules, equity=equity,
                                     floor=floor, cache_dir=cache_dir)

        base = await crashes(params) if crash_test else []
        for t in sorted(winners, key=lambda t: t.validation_return, reverse=True):
            reason = crash_check(base, await crashes(t.params)) if crash_test else None
            if reason is None:
                chosen = t
                break
            crash_notes[id(t)] = reason
    events = []
    summary = {
        "parameter": name,
        "current": {"rules": params, "train": round(current.train_return, 2),
                    "validation": round(current.validation_return, 2),
                    "drawdown": round(current.validation_drawdown, 2)},
        "variants": [{"rules": t.params, "train": round(t.train_return, 2),
                      "validation": round(t.validation_return, 2), "drawdown": round(t.validation_drawdown, 2)}
                     for t in tried],
    }
    def why_not(t: RunScore) -> str:
        """Why a variant that did better recently was still not adopted."""
        if id(t) in crash_notes:
            return f" (but {crash_notes[id(t)]})"
        if t in winners or t.validation_return < current.validation_return + MIN_IMPROVEMENT:
            return ""
        if worse_in_a_half(current, t):
            return " (but only better in one half of the last %d days)" % VALIDATION_DAYS
        if t.train_return < current.train_return:
            return f" (but worse before: {t.train_return:+.1f}% vs {current.train_return:+.1f}%)"
        return f" (but deeper drop: {t.validation_drawdown:.1f}% vs {current.validation_drawdown:.1f}%)"

    tried_text = "; ".join(
        f"{t.params[name]}: {t.validation_return:+.1f}%{why_not(t)}" for t in tried
    ) or "no other values"
    if chosen is current:
        events.append(("rules_kept", (
            f"Tested {name} on the past {HISTORY_DAYS} days. Current {params.get(name)}: {current.validation_return:+.1f}% "
            f"on the last {VALIDATION_DAYS} days; tried {tried_text}. Nothing beat it clearly — kept."
        ), summary))
    else:
        events.append(("rules_changed", (
            f"Learned: {name} {params.get(name)} -> {chosen.params[name]}. On the last {VALIDATION_DAYS} days "
            f"{chosen.validation_return:+.1f}% instead of {current.validation_return:+.1f}%, and no worse before. "
            f"Now: {describe(chosen.params)}."
        ), summary))

    model, threshold, message, details = learn_trade_model(chosen, validation_start, live_trades)
    events.append(("trade_model", message, details))

    if weekly_report:
        starting = STARTING_RULES.get(market)
        fixed = current if starting is None or starting == params else await run(starting)
        hold = current.hold_validation
        events.append(("weekly_report", (
            f"Last {VALIDATION_DAYS} days, replayed: learned rules {chosen.validation_return:+.1f}%, "
            f"starting rules {fixed.validation_return:+.1f}%, just holding "
            f"{'n/a' if hold is None else f'{hold:+.1f}%'}."
        ), {"learned": round(chosen.validation_return, 2), "starting": round(fixed.validation_return, 2),
            "hold": hold}))

    return LearningOutcome(
        params=chosen.params, model=model, model_threshold=threshold,
        next_parameter=(next_parameter + 1) % len(PARAMETERS), events=events,
    )
