import unittest

from xrp_xlm_bot.claude_agent import ClaudeDecisionError, ClaudeDecisionAgent


class ClaudeDecisionAgentTests(unittest.TestCase):
    def test_accepts_only_enum_signals(self) -> None:
        self.assertEqual(
            ClaudeDecisionAgent.parse_decision({"signal": "hold", "reason": "insufficient evidence"}),
            ("hold", "insufficient evidence"),
        )

    def test_rejects_order_instructions_and_malformed_results(self) -> None:
        for value in (
            {"signal": "buy 100%", "reason": "go all in"},
            {"signal": ["buy"], "reason": "malformed"},
            {"signal": "buy"},
            "buy",
            None,
        ):
            with self.subTest(value=value):
                with self.assertRaises(ClaudeDecisionError):
                    ClaudeDecisionAgent.parse_decision(value)

    def test_truncates_model_rationale(self) -> None:
        signal, reason = ClaudeDecisionAgent.parse_decision(
            {"signal": "hold", "reason": "x" * 500}
        )
        self.assertEqual(signal, "hold")
        self.assertEqual(len(reason), 400)


if __name__ == "__main__":
    unittest.main()
