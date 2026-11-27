import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import ccxt

from xrp_xlm_bot.bot import OrderSubmissionError, TradingBot
from xrp_xlm_bot.config import Settings
from xrp_xlm_bot.equity import EquityGuard


class BotExchangeTests(unittest.TestCase):
    def _demo_settings(self, symbols: str = "XRP/USDT") -> Settings:
        env = {
            "BOT_MODE": "demo",
            "BOT_SYMBOLS": symbols,
            "BOT_FAST_PERIOD": "2",
            "BOT_SLOW_PERIOD": "3",
            "OKX_API_KEY": "key",
            "OKX_SECRET": "secret",
            "OKX_PASSWORD": "passphrase",
        }
        with patch.dict(os.environ, env, clear=True):
            return Settings.from_env()

    def _bot_with_exchange(self, settings: Settings, exchange: Mock) -> TradingBot:
        with patch("xrp_xlm_bot.bot.ccxt.okx", return_value=exchange):
            return TradingBot(settings)

    def test_exposure_snapshot_includes_unconfigured_supported_asset(self) -> None:
        exchange = Mock()
        exchange.fetch_balance.return_value = {
            "free": {"USDT": 100, "XRP": 2, "XLM": 3},
            "total": {"USDT": 100, "XRP": 2, "XLM": 12},
        }
        bot = self._bot_with_exchange(self._demo_settings(), exchange)

        quote_free, free_assets, total_assets, quote_total, other_assets = bot._balance_snapshot()

        self.assertEqual(quote_free, 100)
        self.assertEqual(free_assets, {"XRP": 2})
        self.assertEqual(total_assets, {"XRP": 2, "XLM": 12})
        self.assertEqual(quote_total, 100)
        self.assertEqual(other_assets, {})

    def test_estimated_exposure_values_both_assets(self) -> None:
        exposure = TradingBot._estimated_exposure(
            {"XRP": 2, "XLM": 12},
            {"XRP/USDT": 1.0, "XLM/USDT": 0.5},
        )

        self.assertEqual(exposure, 8.0)

    def test_market_buy_uses_quote_currency_cost(self) -> None:
        exchange = Mock()
        exchange.cost_to_precision.return_value = "10.0"
        exchange.market.return_value = {"limits": {"cost": {"min": 1}}}
        exchange.create_order.return_value = {"filled": 10.5, "cost": 10.0}
        bot = self._bot_with_exchange(self._demo_settings(), exchange)

        filled, spent = bot._buy_for_quote("XRP/USDT", 10, 1)

        self.assertEqual((filled, spent), (10.5, 10.0))
        exchange.create_order.assert_called_once_with(
            "XRP/USDT",
            "market",
            "buy",
            10.0,
            params={"tgtCcy": "quote_ccy", "cost": 10.0},
        )

    def test_first_demo_run_accepts_only_clean_hundred_usdt_account(self) -> None:
        exchange = Mock()
        bot = self._bot_with_exchange(self._demo_settings(), exchange)
        with tempfile.TemporaryDirectory() as directory:
            bot.equity_guard = EquityGuard(100, Path(directory) / "state.json")
            equity = bot._validate_initial_account(
                100,
                100,
                {"XRP": 0, "XLM": 0},
                {"XRP/USDT": 1, "XLM/USDT": 1},
                {},
            )
            self.assertEqual(equity, 100)
            self.assertTrue(bot.equity_guard.initialized)

    def test_first_demo_run_rejects_existing_coin_positions(self) -> None:
        bot = self._bot_with_exchange(self._demo_settings(), Mock())
        with self.assertRaisesRegex(RuntimeError, "no pre-existing XRP/XLM"):
            bot._validate_initial_account(
                100,
                100,
                {"XRP": 1, "XLM": 0},
                {"XRP/USDT": 1, "XLM/USDT": 1},
                {},
            )

    def test_first_demo_run_rejects_locked_or_untracked_funds(self) -> None:
        bot = self._bot_with_exchange(self._demo_settings(), Mock())
        prices = {"XRP/USDT": 1, "XLM/USDT": 1}
        with self.assertRaisesRegex(RuntimeError, "freely available"):
            bot._validate_initial_account(80, 100, {"XRP": 0, "XLM": 0}, prices, {})
        with self.assertRaisesRegex(RuntimeError, "no other asset balances"):
            bot._validate_initial_account(
                100, 100, {"XRP": 0, "XLM": 0}, prices, {"BTC": 0.001}
            )

    def test_uncertain_order_failure_does_not_consume_signal_candle(self) -> None:
        exchange = Mock()
        exchange.fetch_ohlcv.return_value = [
            [index, 0, 0, 0, close, 0]
            for index, close in enumerate([6, 5, 4, 3, 2, 5, 5])
        ]
        exchange.cost_to_precision.return_value = "10.0"
        exchange.market.return_value = {"limits": {"cost": {"min": 1}}}
        exchange.create_order.side_effect = TimeoutError("simulated timeout")
        bot = self._bot_with_exchange(self._demo_settings(), exchange)

        with self.assertRaises(OrderSubmissionError):
            bot._process_symbol("XRP/USDT", 1, 20, {"XRP": 0}, 0)

        self.assertNotIn("XRP/USDT", bot.last_candle)

    def test_equal_split_caps_buys_at_fifty_usdt_per_pair(self) -> None:
        env = {
            "BOT_MODE": "paper",
            "BOT_SYMBOLS": "XRP/USDT,XLM/USDT",
            "BOT_FAST_PERIOD": "2",
            "BOT_SLOW_PERIOD": "3",
            "BOT_MAX_ORDER_USDT": "60",
        }
        with patch.dict(os.environ, env, clear=True):
            settings = Settings.from_env()
        exchange = Mock()
        exchange.fetch_ohlcv.return_value = [
            [index, 0, 0, 0, close, 0]
            for index, close in enumerate([6, 5, 4, 3, 2, 5, 5])
        ]
        exchange.amount_to_precision.side_effect = lambda _symbol, amount: str(amount)
        exchange.market.return_value = {"limits": {}}
        bot = self._bot_with_exchange(settings, exchange)
        assets = {"XRP": 0.0, "XLM": 0.0}
        asset_exposures = {"XRP": 0.0, "XLM": 0.0}

        quote, exposure, assets = bot._process_symbol(
            "XRP/USDT", 1, 100, assets, 0, asset_exposures, 50
        )
        quote, exposure, assets = bot._process_symbol(
            "XLM/USDT", 1, quote, assets, exposure, asset_exposures, 0
        )

        self.assertEqual(assets, {"XRP": 50.0, "XLM": 50.0})
        self.assertEqual(asset_exposures, {"XRP": 50.0, "XLM": 50.0})
        self.assertEqual(quote, 0.0)
        self.assertEqual(exposure, 100.0)

    def test_startup_retries_transient_network_failure(self) -> None:
        exchange = Mock()
        bot = self._bot_with_exchange(self._demo_settings(), exchange)
        with patch.object(
            bot,
            "_validate_markets",
            side_effect=[ccxt.NetworkError("temporary"), None],
        ) as validate, patch("xrp_xlm_bot.bot.time.sleep") as sleep:
            bot._validate_startup()

        self.assertEqual(validate.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_exchange_is_closed_if_startup_validation_fails(self) -> None:
        exchange = Mock()
        bot = self._bot_with_exchange(self._demo_settings(), exchange)
        with patch.object(bot, "_validate_startup", side_effect=ValueError("bad market")):
            with self.assertRaisesRegex(ValueError, "bad market"):
                bot.run()
        exchange.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()