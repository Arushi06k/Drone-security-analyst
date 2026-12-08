import unittest
from experiments import run


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run()

    def test_temporal_results_match_episode_labels_and_stateless_outputs(self):
        cases = self.report["experiment_a"]
        for name, count, expected in (("sustained", 19, ["F011"]), ("brief", 1, []), ("gap", 2, [])):
            with self.subTest(name=name):
                row = cases[name]
                self.assertEqual([d["frame_id"] for d in row["temporal"]], expected)
                self.assertEqual(row["expected_alert_frames"], expected)
                self.assertEqual(len(row["single_frame"]), count)
                self.assertEqual(row["single_frame"][0]["frame_id"], "F001")

    def test_identity_is_only_policy_difference_and_other_subjects_are_unchanged(
        self,
    ):
        variants = self.report["experiment_b"]
        off, on = variants["exemption_off"], variants["exemption_on"]
        self.assertEqual(off["input_sha256"], on["input_sha256"])
        self.assertEqual({**off["policy"], "exempt_verified_guards": True}, on["policy"])
        self.assertEqual([r for r in off["decisions"] if r["subject"] != "PER-002"],
                         [r for r in on["decisions"] if r["subject"] != "PER-002"])
        for row, outcome in ((off, "alert"), (on, "suppressed")):
            guards = [d for d in row["decisions"] if d["subject"] == "PER-002"]
            self.assertEqual([(g["disposition"], g["frame_id"], g["evidence"]) for g in guards],
                             [(outcome, "F011", ["F001", "F011"])])
