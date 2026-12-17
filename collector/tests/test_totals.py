from __future__ import annotations

import unittest

from collector import polymarket_odds as pm
from collector.model import over_probability


class TotalsTest(unittest.TestCase):
    def test_market_key_totals(self):
        m = {"sportsMarketType": "totals", "line": 2.5, "outcomes": '["Over", "Under"]'}
        self.assertEqual(pm.market_key(m), "total2.5")
        self.assertIsNone(pm.market_key({"sportsMarketType": "totals", "line": 2.5, "outcomes": '["Under", "Over"]'}))
        self.assertIsNone(pm.market_key({"sportsMarketType": "totals", "outcomes": '["Over", "Under"]'}))

    def test_over_probability_bo3(self):
        sc = {"2-0": 0.3, "2-1": 0.25, "1-2": 0.2, "0-2": 0.25}
        self.assertAlmostEqual(over_probability(sc, 2.5), 0.45)
        self.assertAlmostEqual(over_probability(sc, 1.5), 1.0)

    def test_over_probability_bo5_and_bad_input(self):
        sc = {"3-0": 0.2, "3-1": 0.2, "3-2": 0.1, "2-3": 0.1, "1-3": 0.2, "0-3": 0.2}
        self.assertAlmostEqual(over_probability(sc, 3.5), 0.6)
        self.assertAlmostEqual(over_probability(sc, 4.5), 0.2)
        self.assertIsNone(over_probability({}, 2.5))
        self.assertIsNone(over_probability({"x": 1.0}, 2.5))


if __name__ == "__main__":
    unittest.main()
