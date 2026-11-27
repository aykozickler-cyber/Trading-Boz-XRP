import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from xrp_xlm_bot.equity import EquityGuard


class EquityGuardTests(unittest.TestCase):
    def test_doubles_budget_then_persists_shutdown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            guard = EquityGuard(100, state_path, target_equity_usdt=200)
            guard.initialize(100)

            self.assertEqual(guard.check(199.99), None)
            self.assertIn("profit target", guard.check(200) or "")

            restarted = EquityGuard(100, state_path, target_equity_usdt=200)
            self.assertTrue(restarted.halted)
            self.assertIn("profit target", restarted.check(150) or "")

    def test_default_long_term_target_is_one_million(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            guard = EquityGuard(100, Path(directory) / "state.json")
            self.assertEqual(guard.target_equity, 1_000_000)

    def test_stops_at_fifty_usdt_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            guard = EquityGuard(100, state_path)
            guard.initialize(100)

            self.assertEqual(guard.stop_equity, 50)
            self.assertIsNone(guard.check(50))
            self.assertIn("loss floor", guard.check(49.99) or "")
            restarted = EquityGuard(100, state_path)
            self.assertTrue(restarted.halted)

    def test_stops_after_ninety_days_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            start = datetime(2026, 1, 1, tzinfo=timezone.utc)
            guard = EquityGuard(100, state_path)
            guard.initialize(100, now=start)

            self.assertIsNone(guard.check(100, now=start + timedelta(days=89)))
            self.assertIn("90-day time limit", guard.check(100, now=start + timedelta(days=90)) or "")
            self.assertTrue(EquityGuard(100, state_path).halted)

    def test_agent_call_budget_is_persisted_per_utc_day(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            start = datetime(2026, 1, 1, tzinfo=timezone.utc)
            guard = EquityGuard(100, state_path)
            guard.initialize(100, now=start)

            self.assertTrue(guard.allow_agent_call(1, now=start))
            self.assertFalse(guard.allow_agent_call(1, now=start + timedelta(hours=1)))
            restarted = EquityGuard(100, state_path)
            self.assertFalse(restarted.allow_agent_call(1, now=start + timedelta(hours=2)))
            self.assertTrue(restarted.allow_agent_call(1, now=start + timedelta(days=1)))

    def test_rejects_first_run_with_incorrect_bankroll(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            guard = EquityGuard(100, Path(directory) / "state.json")
            with self.assertRaisesRegex(ValueError, "approximately 100.00 USDT"):
                guard.initialize(150)

    def test_invalid_equity_valuation_persists_a_safety_stop(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            guard = EquityGuard(100, state_path)
            guard.initialize(100)

            self.assertIn("invalid account equity", guard.check(float("nan")) or "")
            self.assertTrue(EquityGuard(100, state_path).halted)

    def test_rejects_non_finite_saved_starting_equity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state_path.write_text(
                '{"starting_equity_usdt": NaN, "target_equity_usdt": 1000000, '
                '"duration_days": 90, "started_at_utc": "2026-01-01T00:00:00+00:00", '
                '"halted": false}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "Saved starting equity is invalid"):
                EquityGuard(100, state_path)

    def test_paper_wallet_survives_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            guard = EquityGuard(100, state_path)
            guard.initialize(100)
            guard.save_paper_wallet(25, {"XRP": 40, "XLM": 60})

            restarted = EquityGuard(100, state_path)
            self.assertEqual(
                restarted.load_paper_wallet(100, {"XRP": 0, "XLM": 0}),
                (25, {"XRP": 40, "XLM": 60}),
            )

    def test_rejects_corrupted_or_mismatched_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state_path.write_text("not json", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Cannot safely load"):
                EquityGuard(100, state_path)

            state_path.write_text(
                '{"starting_equity_usdt": 200, "target_equity_usdt": 1000000, '
                '"duration_days": 90, "started_at_utc": "2026-01-01T00:00:00+00:00", '
                '"halted": false}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "differs from the saved"):
                EquityGuard(100, state_path)


if __name__ == "__main__":
    unittest.main()
