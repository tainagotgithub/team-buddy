import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.intent import FALLBACK, classify, make_model_classifier, normalize, parse_json  # noqa: E402
from opsbrain.llm import Models  # noqa: E402

RULES = [
    ("details", re.compile(r"\b(?:details?|detalhes?|item)\b\D{0,12}(?P<n>\d{1,2})\b")),
    ("handoff", re.compile(r"\bhandoff\b|\bpassagem\b")),
]
ALLOWED = ["details", "handoff", "create_card", "check_vault"]
SIDE_EFFECTS = frozenset({"create_card"})


class FakeApi:
    def __init__(self, text):
        self.text = text
        self.calls = 0

    def converse(self, **kwargs):
        self.calls += 1
        return {"output": {"message": {"content": [{"text": self.text}]}}}


def model(reply):
    api = FakeApi(reply)
    return make_model_classifier(api, Models("small-v1", "strong-v1"), ALLOWED), api


class NormalizeTest(unittest.TestCase):
    def test_accents_case_and_number_words(self):
        self.assertEqual(normalize("Detalhes do ITEM três"), "detalhes do item 3")
        self.assertEqual(normalize("item  Three ?"), "item 3?")


class RulesTest(unittest.TestCase):
    def test_rule_wins_and_never_calls_the_model(self):
        clf, api = model('{"intent": "create_card", "confidence": 1}')
        out = classify("Details of item three", RULES, allowed=ALLOWED, model_classify=clf)
        self.assertEqual((out.name, out.source, out.slots), ("details", "rule", {"n": "3"}))
        self.assertEqual(api.calls, 0)

    def test_number_words_and_accents_now_match_without_a_model(self):
        out = classify("detalhes do item três", RULES, allowed=ALLOWED)
        self.assertEqual(out.slots, {"n": "3"})


class ModelNetTest(unittest.TestCase):
    def test_model_classifies_a_new_phrasing(self):
        clf, _ = model('Sure: {"intent": "check_vault", "slots": {"topic": "failover"}, "confidence": 0.9}')
        out = classify("anything on failover in our docs?", RULES, allowed=ALLOWED, model_classify=clf)
        self.assertEqual((out.name, out.source), ("check_vault", "model"))
        self.assertFalse(out.needs_confirmation)

    def test_side_effects_from_the_model_need_confirmation(self):
        clf, _ = model('{"intent": "create_card", "confidence": 0.95}')
        out = classify("we should track this", RULES, allowed=ALLOWED, model_classify=clf,
                       side_effecting=SIDE_EFFECTS)
        self.assertTrue(out.needs_confirmation)

    def test_unsafe_outputs_fall_back(self):
        for reply in ['{"intent": "delete_everything", "confidence": 1}',   # outside the closed list
                      '{"intent": "details", "confidence": 0.3}',            # low confidence
                      "not json at all",                                      # invalid
                      '{"intent": "details", "confidence": "high"}']:         # bad confidence
            clf, _ = model(reply)
            out = classify("hmm", RULES, allowed=ALLOWED, model_classify=clf)
            self.assertEqual((out.name, out.source), (FALLBACK, "fallback"), reply)

    def test_no_model_configured_falls_back(self):
        self.assertEqual(classify("hmm", RULES, allowed=ALLOWED).name, FALLBACK)

    def test_unmatched_phrasings_are_logged(self):
        seen = []
        classify("Something  NEW", RULES, allowed=ALLOWED, on_unmatched=seen.append)
        self.assertEqual(seen, ["something new"])


class ParseTest(unittest.TestCase):
    def test_parse_json(self):
        self.assertEqual(parse_json('x {"a": 1} y'), {"a": 1})
        self.assertIsNone(parse_json("[1, 2]"))
        self.assertIsNone(parse_json("{broken"))


if __name__ == "__main__":
    unittest.main()
