import os
import unittest
from unittest.mock import patch

from xrp_xlm_bot.config import LIVE_CLAUDE_CONFIRMATION, LIVE_CONFIRMATION, Settings


class SettingsTests(unittest.TestCase):
    def test_defaults_are_paper_and_spot_pair_limited(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.mode, "paper")
        self.assertEqual(settings.symbols, ("XRP/USDT", "XLM/USDT"))
        self.assertEqual(settings.starting_budget_usdt, 100)
        self.assertEqual(settings.paper_start_usdt, 100)
        self.assertEqual(settings.max_total_exposure_usdt, 100)

    def test_live_mode_requires_explicit_confirmation(self) -> None:
        env = {
            "BOT_MODE": "live",
            "OKX_API_KEY": "key",
            "OKX_SECRET": "secret",
            "OKX_PASSWORD": "passphrase",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "Live mode blocked"):
                Settings.from_env()

    def test_live_mode_requires_all_confirmation_and_credentials(self) -> None:
        env = {
            "BOT_MODE": "live",
            "OKX_API_KEY": "key",
            "OKX_SECRET": "secret",
            "OKX_PASSWORD": "passphrase",
            "LIVE_TRADING_CONFIRM": LIVE_CONFIRMATION,
        }
        with patch.dict(os.environ, env, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.mode, "live")

    def test_rejects_unsupported_symbols(self) -> None:
        with patch.dict(os.environ, {"BOT_SYMBOLS": "BTC/USDT"}, clear=True):
            with self.assertRaisesRegex(ValueError, "only XRP/USDT and XLM/USDT"):
                Settings.from_env()

    def test_rejects_duplicate_symbols(self) -> None:
        with patch.dict(os.environ, {"BOT_SYMBOLS": "XRP/USDT,XRP/USDT"}, clear=True):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                Settings.from_env()

    def test_rejects_unsupported_timeframe(self) -> None:
        with patch.dict(os.environ, {"BOT_TIMEFRAME": "not-a-timeframe"}, clear=True):
            with self.assertRaisesRegex(ValueError, "BOT_TIMEFRAME"):
                Settings.from_env()

    def test_rejects_non_finite_risk_values(self) -> None:
        for value in ("nan", "inf", "-inf"):
            with self.subTest(value=value):
                with patch.dict(os.environ, {"BOT_MAX_TOTAL_EXPOSURE_USDT": value}, clear=True):
                    with self.assertRaisesRegex(ValueError, "finite number"):
                        Settings.from_env()

    def test_rejects_non_finite_poll_interval(self) -> None:
        with patch.dict(os.environ, {"BOT_POLL_SECONDS": "nan"}, clear=True):
            with self.assertRaisesRegex(ValueError, "finite number"):
                Settings.from_env()

    def test_claude_agent_requires_api_key_and_model(self) -> None:
        env = {"ZEUS_CLAUDE_AGENT_ENABLED": "true", "ANTHROPIC_MODEL": "model-id"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "ANTHROPIC_API_KEY"):
                Settings.from_env()

    def test_claude_live_mode_needs_separate_confirmation(self) -> None:
        env = {
            "BOT_MODE": "live",
            "OKX_API_KEY": "key",
            "OKX_SECRET": "secret",
            "OKX_PASSWORD": "passphrase",
            "LIVE_TRADING_CONFIRM": LIVE_CONFIRMATION,
            "ZEUS_CLAUDE_AGENT_ENABLED": "true",
            "ANTHROPIC_API_KEY": "anthropic-key",
            "ANTHROPIC_MODEL": "model-id",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "ZEUS_CLAUDE_LIVE_CONFIRM"):
                Settings.from_env()
            env["ZEUS_CLAUDE_LIVE_CONFIRM"] = LIVE_CLAUDE_CONFIRMATION
            with patch.dict(os.environ, env, clear=True):
                self.assertTrue(Settings.from_env().claude_agent_enabled)


if __name__ == "__main__":
    unittest.main()
