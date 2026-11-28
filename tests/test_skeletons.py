import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain import agent, handler  # noqa: E402
from opsbrain.mcp_guard import BoundedLogTools, Limits, redact  # noqa: E402
from opsbrain.supervise import supervise  # noqa: E402
from opsbrain.vault import Note  # noqa: E402


class HandlerTest(unittest.TestCase):
    def test_routes_by_flow_and_by_bus_event(self):
        self.assertTrue(handler.handle({"flow": "ping"})["ok"])
        out = handler.handle({"detail-type": "Investigation Completed"})
        self.assertEqual(out["flow"], "investigation")

    def test_unknown_flow_is_reported(self):
        out = handler.handle({"flow": "nope"})
        self.assertFalse(out["ok"])
        self.assertIn("nope", out["error"])


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.router = agent.Router([agent.Route("data-space", ("database", "replica"))], "default-space")

    def test_router_explicit_topic_wins(self):
        self.assertEqual(self.router.space_for("is the replica lagging?"), "data-space")
        self.assertEqual(self.router.space_for("anything else"), "default-space")

    def test_vault_answer_does_not_call_agent(self):
        notes = [Note(Path("g.md"), {"title": "Gateway", "generated_at": "t"}, "The gateway routes traffic.")]
        out = agent.ask("how does the gateway work?", notes, {}, agent.FakeAgent(), self.router)
        self.assertTrue(out.startswith("From the vault:"))

    def test_empty_vault_escalates_to_routed_space(self):
        out = agent.ask("is the replica lagging?", [], {}, agent.FakeAgent(), self.router)
        self.assertIn("[data-space]", out)
        self.assertIn("asked the infrastructure agent", out)


class SuperviseTest(unittest.TestCase):
    def run_script(self, replies, **kw):
        replies = iter(replies)
        posted = []
        status = supervise(lambda q: next(replies), posted.append, interval=0, sleep=lambda s: None, **kw)
        return status, posted

    def test_no_update_posts_nothing_then_done_stops(self):
        status, posted = self.run_script(["NO_UPDATE", "NO_UPDATE", "DONE opened a draft PR"])
        self.assertEqual(status, "done")
        self.assertEqual(posted, ["DONE opened a draft PR"])

    def test_waiting_stops(self):
        status, posted = self.run_script(["working on it", "WAITING needs a human"])
        self.assertEqual(status, "waiting")
        self.assertEqual(len(posted), 2)

    def test_bounded_by_max_checks(self):
        status, posted = self.run_script(["NO_UPDATE"] * 5, max_checks=3)
        self.assertEqual((status, posted), ("timeout", []))

    def test_stop_mark_is_honored(self):
        status, _ = self.run_script(["DONE"], should_stop=lambda: True)
        self.assertEqual(status, "stopped")


class McpGuardTest(unittest.TestCase):
    def tools(self, rows, seen=None):
        def backend(q):
            if seen is not None:
                seen.append(q)
            return rows
        return BoundedLogTools(
            backend,
            allowed_indices={"logs-app"},
            mandatory_filters=[{"environment": "production"}],
            return_fields={"ts", "message"},
            limits=Limits(max_rows=2, max_message_chars=30),
        )

    def test_index_and_tool_allowlists(self):
        t = self.tools([])
        with self.assertRaises(ValueError):
            t.call("search_logs", {"index": "secrets"})
        with self.assertRaises(ValueError):
            t.call("delete_logs", {})

    def test_mandatory_filter_window_and_rows_are_enforced(self):
        seen = []
        t = self.tools([{"ts": 1, "message": "a"}] * 5, seen)
        out = t.call("search_logs", {"index": "logs-app", "window_minutes": 10**6})
        self.assertIn({"environment": "production"}, seen[0]["filters"])
        self.assertEqual(seen[0]["window_minutes"], Limits().max_window_minutes)
        self.assertEqual(out["count"], 2)

    def test_fields_redaction_and_truncation(self):
        row = {"ts": 1, "message": "user bob@example.com token=abc123 " + "x" * 100, "secret_col": "leak"}
        out = self.tools([row]).call("search_logs", {"index": "logs-app"})
        event = out["events"][0]
        self.assertNotIn("secret_col", event)
        self.assertNotIn("bob@example.com", event["message"])
        self.assertLessEqual(len(event["message"]), 30)

    def test_redact_patterns(self):
        self.assertIn("[redacted]", redact("Authorization: Bearer abc.def"))
        self.assertIn("[number]", redact("card 1234567890123456"))


if __name__ == "__main__":
    unittest.main()
