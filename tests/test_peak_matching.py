import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.aliases import AliasIndex  # noqa: E402
from opsbrain.llm import Models  # noqa: E402
from opsbrain.peak import Alert, Check, make_alert_classifier, open_hits, snapshot_line  # noqa: E402

INDEX = AliasIndex({"cpu": ["processor", "processador"], "disk": ["storage", "volume"]})
CAPACITY = Check("Capacity", ("cpu", "disk"), exclude=("sandbox",))


class FakeApi:
    def __init__(self, reply="", boom=False):
        self.reply, self.boom, self.calls = reply, boom, 0

    def converse(self, **kwargs):
        self.calls += 1
        if self.boom:
            raise RuntimeError("down")
        return {"output": {"message": {"content": [{"text": self.reply}]}}}


MODELS = Models("small-v1", "strong-v1")


class AliasMatchingTest(unittest.TestCase):
    def test_synonym_in_config_now_vetoes(self):
        alerts = [Alert("a1", "Processador saturado no db-1", True)]
        self.assertEqual(open_hits(CAPACITY, alerts), [])                  # rigid: keywords only
        self.assertEqual(len(open_hits(CAPACITY, alerts, INDEX)), 1)       # aliases as data
        line = snapshot_line(CAPACITY, "healthy", alerts, INDEX)
        self.assertIn("overridden", line)

    def test_exclusions_still_apply_with_aliases(self):
        alerts = [Alert("a1", "Processor saturated on sandbox-1", True)]
        self.assertEqual(open_hits(CAPACITY, alerts, INDEX), [])


class FallbackTest(unittest.TestCase):
    ALERTS = [Alert("a1", "Pods evicted: node pressure", True)]

    def test_model_can_only_add_matches(self):
        yes = make_alert_classifier(FakeApi('{"relevant": true, "confidence": 0.9}'), MODELS)
        self.assertEqual(len(open_hits(CAPACITY, self.ALERTS, INDEX, yes)), 1)

        no = make_alert_classifier(FakeApi('{"relevant": false, "confidence": 0.99}'), MODELS)
        self.assertEqual(open_hits(CAPACITY, self.ALERTS, INDEX, no), [])

    def test_fallback_cannot_remove_a_rule_match(self):
        alerts = [Alert("a1", "CPU saturated", True)]
        always_no = lambda check, alert: False  # noqa: E731
        self.assertEqual(len(open_hits(CAPACITY, alerts, INDEX, always_no)), 1)

    def test_errors_low_confidence_and_bad_json_mean_no(self):
        for api in (FakeApi(boom=True), FakeApi('{"relevant": true, "confidence": 0.2}'),
                    FakeApi("not json"), FakeApi('{"relevant": "yes", "confidence": 1}')):
            fb = make_alert_classifier(api, MODELS)
            self.assertEqual(open_hits(CAPACITY, self.ALERTS, INDEX, fb), [])

    def test_bounded_and_cached(self):
        api = FakeApi('{"relevant": false, "confidence": 1}')
        fb = make_alert_classifier(api, MODELS, max_calls=2)
        alerts = [Alert(f"a{i}", f"weird alert {i}", True) for i in range(5)]
        open_hits(CAPACITY, alerts, INDEX, fb)
        open_hits(CAPACITY, alerts, INDEX, fb)
        self.assertEqual(api.calls, 2)

    def test_rule_matches_and_resolved_alerts_never_call_the_model(self):
        api = FakeApi('{"relevant": true, "confidence": 1}')
        fb = make_alert_classifier(api, MODELS)
        alerts = [Alert("a1", "disk full", True), Alert("a2", "weird", False)]
        open_hits(CAPACITY, alerts, INDEX, fb)
        self.assertEqual(api.calls, 0)


if __name__ == "__main__":
    unittest.main()
