from datetime import time
import unittest

from dashboard_data import search, snapshot
from simulator.generator import generate_frames


class DashboardTests(unittest.TestCase):
    def test_step_and_restart(self):
        frames = generate_frames()
        self.assertEqual(snapshot([]), ([], [], []))
        self.assertEqual(snapshot(frames[:10])[2], [])
        rows, _, decisions = snapshot(frames[:11])
        self.assertEqual([(d["subject"], d["disposition"]) for d in decisions],
                         [("PER-001","alert"), ("PER-002","suppressed")])
        self.assertTrue(all(fid in {f["frame_id"] for f in rows}
                            for d in decisions for fid in d["evidence"]))

    def test_truck_and_inclusive_local_time_search(self):
        frames, events, _ = snapshot(generate_frames())
        results = search(frames, "veh-001")
        self.assertEqual(len(results), 4)
        self.assertEqual([e["frame_id"] for e in events if e["kind"] == "entry"
                          and e["track_id"] == "VEH-001"], ["F020", "F023"])
        self.assertEqual([f["frame_id"] for f in search(results, "Ford",time(12),time(12))],
                         ["F023"])
