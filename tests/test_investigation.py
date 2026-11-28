import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.claims import MemoryClaimStore  # noqa: E402
from opsbrain.investigation import Task, clean, find_thread, handle_completed, should_post, summary  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
GOOD = Task("t1", "Queue write throttling", "medium", incident_ref="INC123",
            cause="Cause: The queue has too little write capacity (2 shards) - near its limit.",
            impact="Some log records were dropped.", action="Increase write capacity.")


class FilterTest(unittest.TestCase):
    def test_noise_is_dropped(self):
        self.assertEqual(should_post(Task("a", primary_task_id="p", incident_ref="I"))[1], "linked_task")
        self.assertEqual(should_post(Task("a"))[1], "housekeeping")
        self.assertEqual(should_post(Task("a", incident_ref="I", kind="health", verdict="NO_IMPACT"))[1], "no_impact")
        self.assertTrue(should_post(GOOD)[0])


class TextTest(unittest.TestCase):
    def test_clean_removes_label_parentheses_and_dashes(self):
        out = clean("Cause: too few shards (2) - near the limit")
        self.assertEqual(out, "too few shards, near the limit.")

    def test_clean_cuts_at_a_clause_boundary(self):
        long = "first clause that is quite long, " + "second clause " * 20
        out = clean(long, limit=60)
        self.assertLessEqual(len(out), 61)
        self.assertTrue(out.endswith("."))

    def test_summary_has_four_lines(self):
        self.assertEqual(len(summary(GOOD).splitlines()), 4)


class ThreadTest(unittest.TestCase):
    def test_latest_message_within_lookback_wins(self):
        recent = (NOW - timedelta(hours=2)).timestamp()
        older = (NOW - timedelta(hours=10)).timestamp()
        ancient = (NOW - timedelta(hours=100)).timestamp()
        msgs = [{"ts": str(older), "text": "alert INC123"}, {"ts": str(recent), "text": "INC123 again"},
                {"ts": str(ancient), "text": "INC123 old"}, {"ts": str(recent), "text": "other"}]
        self.assertEqual(find_thread(msgs, "INC123", NOW), str(recent))
        self.assertIsNone(find_thread(msgs, "INC999", NOW))


class FlowTest(unittest.TestCase):
    def run_flow(self, claims=None, mode="live", space="space-1", task=GOOD, history=None):
        posts = []
        claims = claims or MemoryClaimStore()
        ts = str((NOW - timedelta(hours=1)).timestamp())
        out = handle_completed(
            {"detail": {"space_id": space, "task_id": "t1"}},
            spaces={"space-1": "#alerts"}, claims=claims, fetch_task=lambda _id: task,
            history=history or (lambda ch: [{"ts": ts, "text": "alert INC123"}]),
            post=lambda ch, text, th: posts.append((ch, th)), now=NOW, mode=mode, test_channel="#test",
        )
        return out, posts, ts

    def test_posts_in_the_incident_thread_once(self):
        claims = MemoryClaimStore()
        out, posts, ts = self.run_flow(claims)
        self.assertEqual(posts, [("#alerts", ts)])
        out2, posts2, _ = self.run_flow(claims)
        self.assertEqual(out2, {"skipped": "duplicate"})
        self.assertEqual(posts2, [])

    def test_unknown_space_is_ignored(self):
        out, posts, _ = self.run_flow(space="other")
        self.assertEqual((out, posts), ({"skipped": "unknown_space"}, []))

    def test_shadow_mode_goes_to_the_test_channel(self):
        _, posts, _ = self.run_flow(mode="shadow")
        self.assertEqual(posts[0][0], "#test")

    def test_no_thread_falls_back_to_channel_root(self):
        _, posts, _ = self.run_flow(history=lambda ch: [])
        self.assertEqual(posts, [("#alerts", None)])

    def test_failed_post_releases_the_claim(self):
        claims = MemoryClaimStore()

        def boom(*a):
            raise RuntimeError("down")

        with self.assertRaises(RuntimeError):
            handle_completed({"detail": {"space_id": "space-1", "task_id": "t1"}},
                             spaces={"space-1": "#alerts"}, claims=claims, fetch_task=lambda _id: GOOD,
                             history=lambda ch: [], post=boom, now=NOW)
        self.assertTrue(claims.claim("investigation/t1"))


if __name__ == "__main__":
    unittest.main()
