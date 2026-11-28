import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opsbrain.peak import (  # noqa: E402
    Alert, Check, Period, active_period, detect_changes, open_hits,
    parse_overview, run_if_active, snapshot_line,
)

PERIODS = [Period("event", date(2026, 11, 27), date(2026, 12, 1), "#peak")]
CAPACITY = Check("Capacity", ("cpu", "disk", "memory"), exclude=("sandbox",))


class PeriodTest(unittest.TestCase):
    def test_inclusive_bounds(self):
        self.assertIsNotNone(active_period(PERIODS, date(2026, 11, 27)))
        self.assertIsNotNone(active_period(PERIODS, date(2026, 12, 1)))
        self.assertIsNone(active_period(PERIODS, date(2026, 11, 26)))
        self.assertIsNone(active_period(PERIODS, date(2026, 12, 2)))

    def test_flow_is_noop_outside_period(self):
        calls = []
        self.assertIsNone(run_if_active(PERIODS, date(2026, 6, 1), calls.append))
        self.assertEqual(calls, [])
        run_if_active(PERIODS, date(2026, 11, 28), calls.append)
        self.assertEqual(len(calls), 1)


class VetoTest(unittest.TestCase):
    def test_model_healthy_is_overridden_by_open_alert(self):
        alerts = [Alert("a1", "High CPU on db-1", True)]
        line = snapshot_line(CAPACITY, "Healthy.", alerts)
        self.assertIn("overridden", line)
        self.assertIn("1 open alert", line)

    def test_resolved_alert_does_not_veto(self):
        alerts = [Alert("a1", "High CPU on db-1", False)]
        self.assertEqual(snapshot_line(CAPACITY, "healthy", alerts), "Capacity: healthy")

    def test_duplicates_count_once_and_exclusions_apply(self):
        alerts = [
            Alert("a1", "High CPU on db-1", True),
            Alert("a1", "High CPU on db-1", True),
            Alert("a2", "CPU on sandbox-host", True),
        ]
        self.assertEqual(len(open_hits(CAPACITY, alerts)), 1)

    def test_informative_answer_is_kept(self):
        alerts = [Alert("a1", "High CPU on db-1", True)]
        line = snapshot_line(CAPACITY, "db-1 cpu 91%, near limit", alerts)
        self.assertEqual(line, "Capacity: db-1 cpu 91%, near limit")

    def test_fallback_when_agent_is_silent(self):
        self.assertIn("alert scan only", snapshot_line(CAPACITY, None, []))
        self.assertIn("1 open alert", snapshot_line(CAPACITY, "", [Alert("a", "disk full", True)]))


class ChangeDetectionTest(unittest.TestCase):
    def ok(self):
        return {"indicator": "none", "incidents": []}

    def bad(self, ids=("i1",)):
        return {"indicator": "minor", "incidents": list(ids)}

    def test_baseline_is_silent(self):
        msgs, state = detect_changes({}, {"Cloud": self.ok()})
        self.assertEqual(msgs, [])
        self.assertIn("Cloud", state)

    def test_wobble_once_recovery_once(self):
        _, s = detect_changes({}, {"Cloud": self.ok()})
        msgs, s = detect_changes(s, {"Cloud": self.bad()})
        self.assertEqual(len(msgs), 1)
        msgs, s = detect_changes(s, {"Cloud": self.bad()})  # unchanged: silent
        self.assertEqual(msgs, [])
        msgs, s = detect_changes(s, {"Cloud": self.ok()})
        self.assertEqual(msgs, ["Cloud: recovered"])

    def test_failed_fetch_keeps_previous_state(self):
        _, s = detect_changes({}, {"Cloud": self.bad()})
        msgs, s2 = detect_changes(s, {})
        self.assertEqual(msgs, [])
        self.assertEqual(s2["Cloud"], self.bad())

    def test_new_incident_on_known_wobble_alerts_again(self):
        _, s = detect_changes({}, {"Cloud": self.bad(("i1",))})
        msgs, _ = detect_changes(s, {"Cloud": self.bad(("i1", "i2"))})
        self.assertEqual(len(msgs), 1)


class OverviewTest(unittest.TestCase):
    def test_keeps_two_well_formed_lines(self):
        text = "Sure! Here you go\na: cpu 40% · lag 0s\nb: 5xx 0 · err 0.1%\nc: x · y"
        self.assertEqual(parse_overview(text).count("\n"), 1)

    def test_silence_beats_a_broken_line(self):
        self.assertEqual(parse_overview("I could not read the monitors."), "")


if __name__ == "__main__":
    unittest.main()
