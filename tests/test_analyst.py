from unittest import TestCase
from unittest.mock import patch, MagicMock
import json

from core.analyst import answer, model_summary, summary, summary_facts
from dashboard_data import snapshot
from simulator.generator import generate_frames


class AnalystTests(TestCase):
    def setUp(self):
        self.data = snapshot(generate_frames())

    def test_entries_and_followup(self):
        first = answer("How many times did the truck enter?", *self.data)
        self.assertEqual(first.evidence, ("F020", "F023"))
        second = answer("When did it exit?", *self.data, first.subject)
        self.assertEqual(second.evidence, ("F022",))
        self.assertIn("09:25", second.text)
        self.assertEqual(answer("Where was it last seen?", *self.data, first.subject).evidence,
                         ("F023",))

    def test_empty_and_partial(self):
        self.assertFalse(answer("List alerts", [], [], []).evidence)
        data = snapshot(generate_frames()[:10])
        self.assertEqual(answer("What happened in F011?", *data).evidence, ())
        self.assertFalse(answer("Why was the guard exempted?", *data).evidence)
        self.assertNotIn("loitering alert", summary(data[0], summary_facts(data[0], data[2])).text)

    def test_decision_and_objects(self):
        self.assertEqual(answer("Why was the guard exempted?", *self.data).evidence, ("F001","F011"))
        self.assertIn("VEH-002", answer("What objects were in the video?", *self.data).text)
        self.assertEqual(answer("What is the guard's address?", *self.data).evidence, ())

    def test_model_cannot_invent_a_fact(self):
        frames, _, decisions = self.data
        facts = summary_facts(frames, decisions)
        with patch("core.analyst.urlopen") as call:
            response = MagicMock()
            call.return_value.__enter__.return_value = response
            response.read.return_value = json.dumps({"response": '{"lead":2}'}).encode()
            result = model_summary(frames, facts, "test")
            self.assertIn("frames, VEH-002", result.text)
            response.read.return_value = json.dumps({"response": '{"lead":99}'}).encode()
            with self.assertRaises(ValueError):
                model_summary(frames, facts, "test")
