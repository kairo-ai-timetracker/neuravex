import asyncio
import dataclasses
import unittest
from datetime import datetime, timedelta
from unittest import mock

import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.core import tasks
from backend.app.models import models as m
from tests.test_entry_filters import NOW, _AlwaysLong, _Exchange
from tests.test_exits_and_candles import _Store
from trading_engine.agent import AgentConfig, NeuravexAgent
from trading_engine.learning.trade_model import Trade, apply_filter, choose_threshold, train, win_probability
from trading_engine.learning.tuner import STARTING_RULES, RunScore, better, learn_trade_model, score, variants
from trading_engine.risk.risk_engine import PortfolioState


def _trades(n, seed=0):
    """Trades that lose when `bad` is high and win otherwise, plus noise."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        bad = rng.random()
        out.append(Trade({"bad": bad, "noise": rng.random()}, -10.0 if bad > 0.6 else 8.0))
    return out


class TestTradeModel(unittest.TestCase):
    def test_learns_which_entries_lose(self):
        model = train(_trades(200))
        self.assertLess(win_probability(model, {"bad": 0.9, "noise": 0.5}), 0.3)
        self.assertGreater(win_probability(model, {"bad": 0.1, "noise": 0.5}), 0.7)

    def test_threshold_helps_on_unseen_trades(self):
        model = train(_trades(200))
        chosen = choose_threshold(model, _trades(200))
        check = apply_filter(model, _trades(100, seed=1), chosen.threshold)
        self.assertGreater(check.gain, 0)

    def test_no_threshold_when_nothing_helps(self):
        trades = [Trade({"x": float(i % 2)}, 5.0) for i in range(50)]  # all winners
        self.assertIsNone(choose_threshold(train(trades), trades))


class TestStressTest(unittest.TestCase):
    def test_summary_compares_with_holding(self):
        from trading_engine.learning.stress import CRASHES, CrashResult, summary

        self.assertEqual(set(CRASHES), {"crypto", "stocks", "metals"})
        text = summary([CrashResult("Covid crash 2020", -5.4, 11.5, 6.1, 7, 15),
                        CrashResult("Old crash", -1.0, 2.0, None, 0, 1)])
        self.assertIn("Covid crash 2020: bot -5.4% (deepest drop 11.5%, 7 trades), just holding +6.1%", text)
        self.assertIn("just holding n/a", text)
        self.assertIn("no data", summary([]))


class TestTuner(unittest.TestCase):
    def test_variants_change_one_rule(self):
        stops = [v["stop_atr_multiple"] for v in variants(STARTING_RULES["crypto"], "stop_atr_multiple")]
        self.assertEqual(stops, [2.0, 4.0])
        trends = [v["entry_trend_ema"] for v in variants(STARTING_RULES["crypto"], "entry_trend_ema")]
        self.assertEqual(trends, [None, 100])

    def test_a_variant_must_win_on_both_parts(self):
        current = RunScore({}, train_return=5.0, validation_return=2.0, validation_drawdown=4.0, trades=[])
        self.assertTrue(better(current, RunScore({}, 5.0, 3.5, 5.0, [])))
        self.assertFalse(better(current, RunScore({}, 4.0, 9.0, 4.0, [])))  # worse before: luck
        self.assertFalse(better(current, RunScore({}, 6.0, 2.5, 4.0, [])))  # not clearly better
        self.assertFalse(better(current, RunScore({}, 6.0, 9.0, 7.0, [])))  # deeper drop

    def test_a_win_from_one_lucky_half_is_not_enough(self):
        current = RunScore({}, 5.0, 2.0, 4.0, [], validation_halves=(1.0, 1.0))
        self.assertTrue(better(current, RunScore({}, 5.0, 3.5, 4.0, [], validation_halves=(1.5, 2.0))))
        self.assertFalse(better(current, RunScore({}, 5.0, 3.5, 4.0, [], validation_halves=(-1.0, 4.5))))

    def test_score_splits_the_curve(self):
        start = datetime(2026, 1, 1)
        curve = [((start + timedelta(days=d)).isoformat(), e) for d, e in [(0, 100), (10, 110), (20, 99), (30, 121)]]
        run = score({}, {"curve": curve, "trades": []}, start + timedelta(days=10))
        self.assertAlmostEqual(run.train_return, 10.0)
        self.assertAlmostEqual(run.validation_return, 10.0)
        self.assertAlmostEqual(run.validation_drawdown, 10.0)

    def test_rejected_variant_says_why(self):
        import contextlib

        from trading_engine.learning import tuner

        scores = iter([RunScore({}, 5.0, -1.7, 4.0, []), RunScore({}, 3.0, 1.3, 4.0, []),
                       RunScore({}, 5.0, -2.0, 4.0, [])])

        async def fake_run(*_a, **_k):
            return {}

        with mock.patch.object(tuner, "replay", fake_run), mock.patch.object(tuner, "score", lambda params, *a: dataclasses.replace(next(scores), params=params)), \
                contextlib.suppress(StopIteration):
            outcome = asyncio.run(tuner.learn(
                market="stocks", symbols=[], params=STARTING_RULES["stocks"], next_parameter=0,
                now=datetime(2026, 12, 7), live_trades=[], equity=1000, floor=None,
            ))
        self.assertEqual(outcome.events[0][0], "rules_kept")
        self.assertIn("2.0: +1.3% (but worse before: +3.0% vs +5.0%)", outcome.events[0][1])

    def test_crash_check(self):
        from trading_engine.learning.stress import CrashResult
        from trading_engine.learning.tuner import crash_check

        old = [CrashResult("A", -0.1, 13.5, -20, 1, 1), CrashResult("B", 8.5, 9.6, -18, 1, 1)]
        self.assertIsNone(crash_check(old, [CrashResult("A", -0.5, 13.0, 0, 1, 1), CrashResult("B", 8.0, 9.0, 0, 1, 1)]))
        self.assertIn("worse in old crashes", crash_check(old, [CrashResult("A", -0.8, 13.5, 0, 1, 1),
                                                                CrashResult("B", -0.8, 10.3, 0, 1, 1)]))
        self.assertIn("falls deeper", crash_check(old, [CrashResult("A", 0.0, 16.0, 0, 1, 1)]))
        self.assertIsNone(crash_check(old, [CrashResult("C", -50, 60, 0, 1, 1)]))  # no common crash

    def test_a_winner_that_fails_the_crashes_is_not_adopted(self):
        import contextlib

        from trading_engine.learning import tuner
        from trading_engine.learning.stress import CrashResult

        # current, then variants 2.0 (wins recently) and 4.0
        scores = iter([RunScore({}, 5.0, -2.8, 4.0, []), RunScore({}, 5.0, -1.0, 4.0, []),
                       RunScore({}, 5.0, -3.0, 4.0, [])])

        async def fake_run(*_a, **_k):
            return {}

        async def fake_crashes(*, params, **_):
            return [CrashResult("2022", 8.5 if params["stop_atr_multiple"] == 3.0 else -0.8, 10.0, -18, 1, 1)]

        with mock.patch.object(tuner, "replay", fake_run), \
                mock.patch.object(tuner, "score", lambda params, *a: dataclasses.replace(next(scores), params=params)), \
                mock.patch.object(tuner, "stress_test", fake_crashes), contextlib.suppress(StopIteration):
            outcome = asyncio.run(tuner.learn(
                market="stocks", symbols=[], params=STARTING_RULES["stocks"], next_parameter=0,
                now=datetime(2026, 12, 7), live_trades=[], equity=1000, floor=None,
            ))
        self.assertEqual(outcome.params["stop_atr_multiple"], 3.0)
        self.assertEqual(outcome.events[0][0], "rules_kept")
        self.assertIn("2.0: -1.0% (but worse in old crashes: -0.8% vs +8.5% on average)", outcome.events[0][1])

    def test_trade_model_needs_enough_trades(self):
        split = datetime(2026, 6, 1)
        run = RunScore({}, 0, 0, 0, trades=[(split - timedelta(days=1), "X", 1.0, {"a": 1.0})] * 5)
        model, threshold, message, _ = learn_trade_model(run, split, [])
        self.assertIsNone(model)
        self.assertIn("too few trades", message)


def _decide(**config):
    state = PortfolioState(equity=10_000, peak_equity=10_000, cash=10_000, daily_pnl=0, daily_start_equity=10_000,
                           open_positions={})
    agent = NeuravexAgent(
        exchange=_Exchange({"X/USDC": 1}), strategies=[_AlwaysLong()], store=_Store(state),
        config=AgentConfig(symbols=["X/USDC"], dry_run=True, **config), account_id="a", clock=lambda: NOW,
    )
    return asyncio.run(agent.run_tick())[0]


class TestAgentUsesTheModel(unittest.TestCase):
    def test_features_are_kept_with_the_entry(self):
        decision = _decide()
        self.assertIn("trend_200", decision.entry_features)
        self.assertEqual(decision.entry_features["strategy_always_long"], 1.0)

    def test_a_losing_kind_of_entry_is_held_back(self):
        always_lose = {"names": ["confidence"], "mean": [0.0], "std": [1.0], "coef": [0.0], "bias": -5.0}
        decision = _decide(entry_model=always_lose, entry_model_threshold=0.5)
        self.assertEqual(decision.action, "NO_TRADE")
        self.assertIn("Learned from past trades", decision.reasons_against[-1])


class TestLearnedRulesInProduction(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        m.Base.metadata.create_all(engine)
        self.session = Session(engine)
        self.account = m.Account(user_id="u1", name="stocks")
        self.session.add(self.account)
        self.session.flush()
        patcher = mock.patch.object(tasks, "ensure_learning_tables")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_starting_rules_until_something_is_learned(self):
        self.assertEqual(tasks._agent_rules(self.session, self.account, "stocks", True), STARTING_RULES["stocks"])

    def test_learned_rules_and_model_apply_to_simulation_only(self):
        model = {"names": [], "mean": [], "std": [], "coef": [], "bias": 0.0}
        self.session.add(m.LearnedSettings(account_id=self.account.id, params={**STARTING_RULES["stocks"],
                         "stop_atr_multiple": 4.0}, model=model, model_threshold=0.45))
        self.session.flush()
        rules = tasks._agent_rules(self.session, self.account, "stocks", True)
        self.assertEqual((rules["stop_atr_multiple"], rules["entry_model_threshold"]), (4.0, 0.45))
        self.assertEqual(tasks._agent_rules(self.session, self.account, "stocks", False), STARTING_RULES["stocks"])

    def test_full_learning_tests_every_rule_in_turn(self):
        import contextlib

        from trading_engine.learning.tuner import PARAMETERS, LearningOutcome

        self.session.add(m.AccountSettings(account_id=self.account.id, symbols=[], paper_trading_enabled=True,
                                           paper_starting_balance=1000.0, paper_balances={}))
        self.session.flush()
        seen = []

        async def fake_learn(*, params, next_parameter, **_):
            seen.append(next_parameter)
            return LearningOutcome(params={**params, "round": next_parameter}, model=None, model_threshold=None,
                                   next_parameter=next_parameter + 1,
                                   events=[("rules_kept", f"r{next_parameter}", {}), ("trade_model", "m", {})])

        with mock.patch.object(tasks, "get_session", lambda: contextlib.nullcontext(self.session)), \
                mock.patch.object(tasks, "learn", fake_learn), \
                mock.patch.object(tasks, "stress_test", mock.AsyncMock(return_value=[])):
            tasks.run_full_learning()
        self.assertEqual(seen, list(range(len(PARAMETERS))))
        row = self.session.get(m.LearnedSettings, str(self.account.id))
        self.assertEqual((row.params["round"], row.next_parameter), (len(PARAMETERS) - 1, len(PARAMETERS)))
        kinds = [e.kind for e in self.session.query(m.LearningEvent).all()]
        self.assertEqual((kinds.count("rules_kept"), kinds.count("trade_model")), (len(PARAMETERS), 1))
        self.assertEqual(kinds.count("stress_test"), 1)

    def test_trade_messages_for_the_phone(self):
        msgs = tasks.trade_messages("stocks", {"USDC": 1000.0, "V": 2.0}, {"V": 100.0},
                                    {"USDC": 500.0, "AAPL": 2.5, "V": 0.0}, {"AAPL/USDC": 200.0, "V/USDC": 110.0})
        self.assertEqual(msgs, [
            ("Neuravex stocks (simulatie): gekocht AAPL", "De bot kocht 2.5 AAPL voor $500."),
            ("Neuravex stocks (simulatie): verkocht V", "De bot verkocht alles V, resultaat +10.0%."),
        ])
        self.assertEqual(tasks.trade_messages("crypto", {"USDC": 5.0}, {}, {"USDC": 5.0}, {}), [])

    def test_short_trade_message(self):
        from backend.app.core.tasks import trade_messages
        (title, body), = trade_messages("crypto", {"USDC": 1000.0}, {}, {"USDC": 0.0, "SOLDOWN": 0.0001},
                                        {"SOLDOWN/USDC": 10_000_000.0})
        self.assertIn("gekocht short SOL", title)
        self.assertEqual(body, "De bot ging short op SOL voor $1,000.")

    def test_stocks_trade_notifies_the_crypto_account(self):
        from backend.app.db.sql_data_store import SqlDataStore
        from trading_engine.execution.paper_exchange import PaperExchange

        crypto = m.Account(user_id="u1", name="default")
        self.session.add(crypto)
        self.session.flush()
        settings = m.AccountSettings(account_id=self.account.id, symbols=[], paper_trading_enabled=True,
                                     paper_starting_balance=1000.0, paper_balances={"USDC": 1000.0},
                                     paper_positions={})
        self.session.add(settings)
        exchange = PaperExchange(starting_balances={"USDC": 500.0, "AAPL": 2.5})
        tasks._persist_paper_state(SqlDataStore(self.session, simulated=True), self.account.id, settings,
                                   exchange, {"AAPL/USDC": 200.0})
        self.session.flush()
        notes = self.session.query(m.PendingNotification).filter_by(kind="sim_trade").all()
        self.assertEqual([(n.account_id, n.title) for n in notes],
                         [(str(crypto.id), "Neuravex stocks (simulatie): gekocht AAPL")])
        self.assertEqual(settings.paper_balances["AAPL"], 2.5)

    def test_status_report_for_the_logs(self):
        self.session.add(m.AccountSettings(account_id=self.account.id, symbols=[], paper_trading_enabled=True,
                                           paper_starting_balance=1000.0, paper_balances={"USDC": 900.0, "V": 0.5}))
        self.session.add(m.PortfolioSnapshot(account_id=self.account.id, equity=1050.0, cash=900.0, exposure=150.0,
                                             drawdown=0.01, open_positions=1, market_regime="SIDEWAYS",
                                             is_simulated=True, taken_at=datetime(2026, 12, 1)))
        self.session.add(m.RiskEvent(account_id=str(self.account.id), event_type="closed_trade_sim", severity="info",
                                     message="", context={"pnl": 12.5}, created_at=datetime(2026, 12, 2)))
        self.session.add(m.LearningEvent(account_id=str(self.account.id), kind="rules_kept", message="Nothing beat it"))
        self.session.flush()
        text = "\n".join(tasks.status_lines(self.session, self.account, now=datetime(2026, 12, 2, 12)))
        self.assertIn("since start +5.00%", text)
        self.assertIn("'V': 0.5", text)
        self.assertIn("closed trades since start 1 (result +12.50 USD), last 24h 1", text)
        self.assertIn("rules_kept: Nothing beat it", text)

    def test_journal_entry_and_push(self):
        import base64, json
        import httpx
        from backend.app.core.journal import append_to_github, journal_entry
        self.session.add(m.AccountSettings(account_id=self.account.id, symbols=[], paper_trading_enabled=True,
                                           paper_starting_balance=1000.0, paper_balances={"USDC": 1000.0}))
        self.session.add(m.LearningEvent(account_id=str(self.account.id), kind="rules_kept", message="Nothing beat it",
                                         created_at=datetime(2026, 12, 2, 1, 45)))
        self.session.flush()
        now = datetime(2026, 12, 2, 2, 0)
        entry = journal_entry(self.session, now, tasks.status_lines, tasks.market_of)
        self.assertIn("## 2026-12-02", entry)
        self.assertIn("rules_kept: Nothing beat it", entry)
        self.assertIn("stand [", entry)

        sent = {}
        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"sha": "abc", "content": base64.b64encode(b"# December\n\nold\n").decode()})
            sent.update(json.loads(request.content))
            return httpx.Response(200, json={})
        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.assertTrue(append_to_github(entry, now, token="t", repo="o/r", client=client))
        written = base64.b64decode(sent["content"]).decode()
        self.assertTrue(written.startswith("# December\n\nold\n\n## 2026-12-02"))
        self.assertEqual(sent["sha"], "abc")
        self.assertFalse(append_to_github(entry, now, token=""))


if __name__ == "__main__":
    unittest.main()
