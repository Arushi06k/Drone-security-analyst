from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing
from core.context_engine import ContextEngine


def frame(number, clock, track="VEH-001", action="observed", zone="Z01", **attributes):
    return {
        "frame_id": f"F{number:03}",
        "timestamp": f"2026-12-07T{clock}",
        "zone": zone,
        "objects": [] if track is None else [
            {"track_id": track, "action": action, "attributes": attributes}
        ],
    }


class ContextEngineTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "context.db"
        self.engine = ContextEngine(self.path)

    def test_repeat_visit_requires_an_observed_exit(self):
        events = self.engine.ingest_many([
            frame(5, "12:00:00+05:30", action="entry"),
            frame(1, "09:15:00+05:30", action="entry", color="blue"),
            frame(3, "09:20:00+05:30", action="entry"),
            frame(4, "09:25:00+05:30", action="exit"),
            frame(2, "09:16:00+05:30", action="parked", zone="Z02"),
        ])
        self.assertEqual(
            [(e["frame_id"], e["kind"]) for e in events if e["kind"] in {"entry", "exit", "repeat_visit"}],
            [("F001", "entry"), ("F004", "exit"), ("F005", "entry"), ("F005", "repeat_visit")],
        )
        snapshot = ContextEngine(self.path).get_track("VEH-001")
        self.assertEqual((snapshot["entries"], snapshot["exits"]), (2, 1))
        self.assertEqual(snapshot["attributes"], {"color": "blue"})
        self.assertEqual([z["zone"] for z in snapshot["zone_history"]], ["Z01", "Z02", "Z01"])
        self.assertEqual(snapshot["first_seen"], "2026-12-07T03:45:00.000000+00:00")
        self.assertEqual(snapshot["last_seen"], "2026-12-07T06:30:00.000000+00:00")

    def test_dwell_uses_real_elapsed_time_and_resets_across_a_gap(self):
        self.engine.ingest_many([
            frame(1, "00:01:00+05:30", "PER-001", "stationary"),
            frame(2, "00:01:42+05:30", "PER-001", "stationary"),
        ])
        snapshot = self.engine.get_track("PER-001")
        self.assertEqual(snapshot["stationary_seconds"], 42)
        self.assertEqual(snapshot["stationary_frame_id"], "F001")
        self.engine.ingest(frame(3, "00:10:00+05:30", "PER-001", "stationary"))
        self.assertEqual(self.engine.get_track("PER-001")["presence_seconds"], 0)
        self.assertEqual(self.engine.get_track("PER-001")["stationary_seconds"], 0)

    def test_same_zone_absence_resets_dwell_but_other_zone_does_not(self):
        self.engine.ingest_many([
            frame(1, "00:01:00+05:30", "PER-001", "stationary"),
            frame(2, "00:01:10+05:30", None, zone="Z02"),
            frame(3, "00:01:20+05:30", "PER-001", "stationary"),
        ])
        self.assertEqual(self.engine.get_track("PER-001")["presence_seconds"], 20)
        self.engine.ingest_many([
            frame(4, "00:01:30+05:30", None),
            frame(5, "00:01:40+05:30", "PER-001", "stationary"),
        ])
        self.assertEqual(self.engine.get_track("PER-001")["stationary_frame_id"], "F005")
        self.assertEqual(self.engine.get_track("PER-001")["stationary_seconds"], 0)

    def test_retry_conflict_and_late_frame(self):
        original = frame(1, "09:15:00+05:30", action="entry")
        self.engine.ingest(original)
        self.engine.ingest(frame(2, "09:25:00+05:30", action="exit"))
        reopened = ContextEngine(self.path)
        self.assertEqual(reopened.ingest(original), [])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            reopened.ingest({**original, "zone": "Z02"})
        with self.assertRaisesRegex(ValueError, "chronological"):
            reopened.ingest(frame(3, "03:50:00+00:00", action="entry"))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM frames").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM context_events").fetchone()[0], 3)

    def test_bad_frame_cannot_partially_commit(self):
        bad = frame(1, "09:15:00+05:30", action="entry")
        bad["objects"].append(bad["objects"][0])
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.engine.ingest(bad)
        self.assertIsNone(self.engine.get_track("VEH-001"))
        self.assertEqual(len(self.engine.ingest(frame(1, "09:15:00+05:30", action="entry"))), 2)

    def test_empty_telemetry_frame_is_indexed_by_time(self):
        row = frame(1, "09:15:00+05:30", None)
        row["telemetry"] = {"battery": 15}
        self.assertEqual(self.engine.ingest(row), [])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute("SELECT frame_id FROM frames WHERE timestamp >= ?",
                           ("2026-12-07T03:45:00.000000+00:00",)).fetchall(),
                [("F001",)],
            )
            self.assertEqual(db.execute("SELECT count(*) FROM frame_objects").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
