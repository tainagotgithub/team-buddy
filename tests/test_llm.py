import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.llm import Models, converse, text_of, validate_pinned  # noqa: E402

MODELS = Models(triage="small-model-v1", generation="strong-model-v1")


class FakeApi:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {"output": {"message": {"content": self.content}}}


class LlmTest(unittest.TestCase):
    def test_tier_picks_the_model_and_no_temperature_is_sent(self):
        api = FakeApi([{"text": "ok"}])
        converse(api, MODELS, "hi", tier="generation")
        self.assertEqual(api.calls[0]["modelId"], "strong-model-v1")
        self.assertNotIn("temperature", api.calls[0]["inferenceConfig"])

    def test_reasoning_block_first_does_not_break_parsing(self):
        api = FakeApi([{"reasoningContent": {"text": "thinking"}}, {"text": "answer"}])
        self.assertEqual(converse(api, MODELS, "q"), "answer")

    def test_floating_alias_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_pinned("strong-model-latest")
        with self.assertRaises(ValueError):
            converse(FakeApi([]), Models("small-model-v1", ""), "q", tier="generation")

    def test_input_cap_fails_loudly(self):
        with self.assertRaises(ValueError):
            converse(FakeApi([{"text": "x"}]), MODELS, "a" * 4000, max_input_tokens=100)

    def test_unknown_tier(self):
        with self.assertRaises(ValueError):
            converse(FakeApi([]), MODELS, "q", tier="huge")

    def test_empty_response(self):
        self.assertEqual(text_of({}), "")


if __name__ == "__main__":
    unittest.main()
