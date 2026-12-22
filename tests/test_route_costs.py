import unittest

from trading_engine.execution.route_costs import ROUND_TRIP_COST, slippage_bps_by_symbol


class TestRouteCosts(unittest.TestCase):
    def test_fee_and_slippage_add_up_to_the_measured_round_trip(self):
        slippage = slippage_bps_by_symbol(taker_fee=0.001)
        for symbol, cost in ROUND_TRIP_COST.items():
            self.assertAlmostEqual(2 * (0.001 + slippage[symbol] / 10_000), cost)
            self.assertGreater(slippage[symbol], 0)


if __name__ == "__main__":
    unittest.main()


class TestSimulationOnlyCoins(unittest.TestCase):
    def test_simulation_only_coins_never_reach_the_wallet(self):
        from trading_engine.execution.route_costs import SIM_ONLY_COST, SIMULATION_COST
        self.assertFalse(set(SIM_ONLY_COST) & set(ROUND_TRIP_COST))
        from trading_engine.execution.inverse import with_inverse
        self.assertEqual(set(SIMULATION_COST), set(with_inverse([*SIM_ONLY_COST, *ROUND_TRIP_COST])))
        self.assertIn("SOL/USDC", slippage_bps_by_symbol())
