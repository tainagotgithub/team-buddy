import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.retrieval import Hit, answer_or_escalate  # noqa: E402


class EscalationTest(unittest.TestCase):
    def test_vault_hit_is_labelled_and_agent_not_called(self):
        called = []
        hit = Hit("a.md", "2026-01-01T00:00:00Z", 1, ["line"])
        out = answer_or_escalate("q", [hit], lambda q: called.append(q) or "x")
        self.assertTrue(out.startswith("From the vault:"))
        self.assertEqual(called, [])

    def test_empty_vault_goes_to_the_agent(self):
        out = answer_or_escalate("topology of app", [], lambda q: f"map for {q}")
        self.assertIn("asked the infrastructure agent", out)
        self.assertIn("map for topology of app", out)

    def test_nobody_left_to_ask(self):
        self.assertEqual(answer_or_escalate("q", []), "Not in the vault.")


if __name__ == "__main__":
    unittest.main()
