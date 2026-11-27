import unittest

from xrp_xlm_bot.risk import allowed_buy_quote


class RiskLimitTests(unittest.TestCase):
    def test_applies_order_exposure_and_balance_caps(self) -> None:
        self.assertEqual(allowed_buy_quote(25, 20, 40, 10, 50), 10)

    def test_blocks_when_exposure_limit_is_reached(self) -> None:
        self.assertEqual(allowed_buy_quote(5, 20, 50, 10, 50), 0)

    def test_caps_to_available_quote_balance(self) -> None:
        self.assertEqual(allowed_buy_quote(8, 3, 0, 10, 50), 3)

    def test_rejects_negative_inputs(self) -> None:
        with self.assertRaises(ValueError):
            allowed_buy_quote(-1, 5, 0, 10, 50)


if __name__ == "__main__":
    unittest.main()
