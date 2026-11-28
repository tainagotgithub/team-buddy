import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.aliases import AliasIndex, stem, stems  # noqa: E402

GROUPS = {
    "cpu": ["processor", "processador", "cpu load"],
    "disk": ["storage", "volume", "iops"],
    "memory": ["memoria", "ram", "oom"],
}


class AliasTest(unittest.TestCase):
    def setUp(self):
        self.index = AliasIndex(GROUPS)

    def test_synonyms_are_data(self):
        self.assertEqual(self.index.match("Processor saturated on db-1"), {"cpu"})
        self.assertEqual(self.index.match("Volume almost full"), {"disk"})

    def test_accents_case_and_plurals(self):
        self.assertEqual(self.index.match("MEMÓRIA acima do limite"), {"memory"})
        self.assertEqual(self.index.match("High CPUs everywhere"), {"cpu"})

    def test_multiword_alias_needs_the_phrase(self):
        self.assertEqual(self.index.match("cpu load is high"), {"cpu"})
        self.assertEqual(self.index.match("load balancer error"), set())

    def test_group_name_is_an_alias_and_unrelated_text_matches_nothing(self):
        self.assertEqual(self.index.match("disk full"), {"disk"})
        self.assertEqual(self.index.match("certificate expiring"), set())

    def test_one_alert_can_match_several_groups(self):
        self.assertEqual(self.index.match("OOM killed, disk and ram pressure"), {"memory", "disk"})

    def test_stem_is_conservative(self):
        self.assertEqual(stem("usages"), "usag")
        self.assertEqual(stem("is"), "is")        # too short to strip
        self.assertEqual(stems("Alertas"), ("alerta",))


if __name__ == "__main__":
    unittest.main()
