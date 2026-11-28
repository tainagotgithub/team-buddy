import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain import collector, newspaper, retrieval, slack_verify, vault  # noqa: E402
from opsbrain.claims import MemoryClaimStore, FileClaimStore, post_once  # noqa: E402
from opsbrain.repeat import Item, classify  # noqa: E402


class ClaimsTest(unittest.TestCase):
    def test_second_claim_loses(self):
        s = MemoryClaimStore()
        self.assertTrue(s.claim("a"))
        self.assertFalse(s.claim("a"))

    def test_file_store_is_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            s = FileClaimStore(d)
            self.assertTrue(s.claim("x/1"))
            self.assertFalse(s.claim("x/1"))

    def test_failed_send_releases_claim(self):
        s = MemoryClaimStore()

        def boom():
            raise RuntimeError("network")

        with self.assertRaises(RuntimeError):
            post_once(s, "k", boom)
        self.assertTrue(post_once(s, "k", lambda: None))


class RepeatTest(unittest.TestCase):
    def test_lifecycle(self):
        d1 = date(2026, 1, 1)
        item = Item("cert:a", "14d", "A expires")
        r = classify({}, [item], d1)
        self.assertEqual([x[1] for x in r.show], ["new"])

        r = classify(r.memory, [item], date(2026, 1, 2))
        self.assertEqual(r.show, [])
        self.assertEqual(len(r.collapsed), 1)

        r = classify(r.memory, [Item("cert:a", "7d", "A expires")], date(2026, 1, 3))
        self.assertEqual([x[1] for x in r.show], ["changed"])

        r = classify(r.memory, [Item("cert:a", "7d", "A expires")], date(2026, 1, 10))
        self.assertEqual([x[1] for x in r.show], ["reminder"])

    def test_forgotten_after_two_weeks(self):
        r = classify({}, [Item("k", "1", "t")], date(2026, 1, 1))
        r = classify(r.memory, [], date(2026, 1, 20))
        self.assertNotIn("k", r.memory)


class SlackVerifyTest(unittest.TestCase):
    def test_valid_old_and_tampered(self):
        sig = slack_verify.sign("s", "1000", "body")
        self.assertTrue(slack_verify.verify("s", "1000", "body", sig, now=1100))
        self.assertFalse(slack_verify.verify("s", "1000", "body", sig, now=5000))
        self.assertFalse(slack_verify.verify("s", "1000", "other", sig, now=1100))
        self.assertFalse(slack_verify.verify("s", "abc", "body", sig, now=1100))


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        vault.write_generated(root / "a.md", title="Gateway", kind="system",
                              body="The edge gateway terminates TLS.\n", tags=["gateway"])
        vault.write_generated(root / "b.md", title="Other", kind="system", body="Nothing here.\n")
        (root / "nofront.md").write_text("no front matter")
        self.notes = vault.load(root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_files_without_front_matter_are_invisible(self):
        self.assertEqual(len(self.notes), 2)

    def test_glossary_alias_finds_note(self):
        g = retrieval.parse_glossary("- edge: gateway")
        hits = retrieval.search(self.notes, "what is edge?", g)
        self.assertEqual(hits[0].path, "a.md")
        self.assertIn("generated_at", retrieval.answer(hits))

    def test_not_found_is_explicit(self):
        self.assertEqual(retrieval.answer(retrieval.search(self.notes, "zzz")), "Not in the vault.")

    def test_max_files(self):
        notes = [vault.Note(Path(f"{i}.md"), {"title": "x"}, "term") for i in range(9)]
        self.assertEqual(len(retrieval.search(notes, "term")), retrieval.MAX_FILES)


class NewspaperTest(unittest.TestCase):
    def test_monday_window_covers_weekend(self):
        self.assertEqual(newspaper.window(date(2026, 1, 5))[0], date(2026, 1, 2))
        self.assertEqual(newspaper.window(date(2026, 1, 6))[0], date(2026, 1, 5))

    def test_end_to_end_posts_once_and_collapses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            collector.collect(collector.fake_certificates, root / "state" / "certs.md", title="Certs")
            sent = []
            claims = MemoryClaimStore()
            mem = root / "memory.json"
            day = date(2026, 1, 6)

            first = newspaper.publish(day, root / "state", mem, claims, sent.append)
            again = newspaper.publish(day, root / "state", mem, claims, sent.append)
            self.assertIsNotNone(first)
            self.assertIsNone(again)  # same day, same claim
            self.assertEqual(len(sent), 1)

            nxt = newspaper.publish(date(2026, 1, 7), root / "state", mem, claims, sent.append)
            self.assertIn("still pending: 2", nxt)
            self.assertEqual(len(json.loads(mem.read_text())), 2)

    def test_failed_send_does_not_advance_memory(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            collector.collect(collector.fake_certificates, root / "state" / "c.md", title="C")
            mem = root / "m.json"

            def boom(_):
                raise RuntimeError("down")

            with self.assertRaises(RuntimeError):
                newspaper.publish(date(2026, 1, 6), root / "state", mem, MemoryClaimStore(), boom)
            self.assertFalse(mem.exists())


if __name__ == "__main__":
    unittest.main()
