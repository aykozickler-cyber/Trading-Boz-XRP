import unittest

from xrp_xlm_bot.strategy import crossover_signal


class CrossoverSignalTests(unittest.TestCase):
    def test_detects_upward_cross(self) -> None:
        self.assertEqual(crossover_signal([6, 5, 4, 3, 2, 5], 2, 3), "buy")

    def test_detects_downward_cross(self) -> None:
        self.assertEqual(crossover_signal([1, 2, 3, 4, 5, 2], 2, 3), "sell")

    def test_holds_with_insufficient_history(self) -> None:
        self.assertEqual(crossover_signal([1, 2, 3], 2, 3), "hold")

    def test_rejects_invalid_periods(self) -> None:
        with self.assertRaises(ValueError):
            crossover_signal([1, 2, 3], 3, 2)


if __name__ == "__main__":
    unittest.main()
