import unittest
from datetime import datetime

import numpy as np

from trading_engine.execution.exchange_interface import Candle
from trading_engine.execution.inverse import (
    SCALE, display_name, invert_candles, invert_rows, inverse_of, is_inverse, underlying, with_inverse,
)


class TestInverse(unittest.TestCase):
    def test_names(self):
        self.assertEqual(inverse_of("SOL/USDC"), "SOLDOWN/USDC")
        self.assertTrue(is_inverse("SOLDOWN/USDC"))
        self.assertFalse(is_inverse("SOL/USDC"))
        self.assertFalse(is_inverse("DOWN/USDC"))
        self.assertEqual(underlying("SOLDOWN/USDC"), "SOL/USDC")
        self.assertEqual(with_inverse(["A/USDC", "ADOWN/USDC"]), ["A/USDC", "ADOWN/USDC"])
        self.assertEqual(display_name("SOLDOWN"), "short SOL")
        self.assertEqual(display_name("SOL"), "SOL")

    def test_a_fall_is_a_rise(self):
        c = invert_candles([Candle(datetime(2026, 1, 1), 100.0, 110.0, 80.0, 90.0, 5.0)])[0]
        self.assertAlmostEqual(c.close / c.open, 100 / 90)
        self.assertAlmostEqual(c.high, SCALE / 80)
        self.assertAlmostEqual(c.low, SCALE / 110)
        rows = invert_rows(np.array([[0, 100.0, 110.0, 80.0, 90.0, 5.0]]))
        self.assertAlmostEqual(rows[0, 2], SCALE / 80)
        self.assertAlmostEqual(rows[0, 3], SCALE / 110)
