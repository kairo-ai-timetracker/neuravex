import unittest

import numpy as np
from psycopg2.extensions import adapt

import backend.app.db.session  # noqa: F401 — registers the numpy adapters
from trading_engine.risk.position_sizing import calculate_position_size


class TestNumpyValues(unittest.TestCase):
    def test_numpy_numbers_are_stored_as_plain_numbers(self):
        self.assertEqual(adapt(np.float64(3.5)).getquoted(), b"3.5")
        self.assertEqual(adapt(np.int64(7)).getquoted(), b"7")
        self.assertEqual(adapt(np.bool_(True)).getquoted(), b"TRUE")

    def test_position_size_is_a_plain_float_with_a_numpy_stop(self):
        result = calculate_position_size(
            account_equity=10_000.0, entry_price=np.float64(400.0), stop_loss_price=np.float64(380.0),
            confidence=0.8, max_trade_risk=0.02, max_position_size_fraction=0.25,
            current_portfolio_exposure_fraction=0.0, max_portfolio_exposure_fraction=0.7,
        )
        self.assertIs(type(result.quantity), float)
        self.assertGreater(result.quantity, 0)


if __name__ == "__main__":
    unittest.main()
