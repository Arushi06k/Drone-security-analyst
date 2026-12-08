from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from core.alert_engine import Policy
from core.context_engine import ContextEngine
from simulator.generator import generate_frames


class AlertTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "alerts.sqlite"
        self.engine = ContextEngine(self.path)
        self.frames = generate_frames()

    def test_demo_evidence_restart_and_replay(self):
        self.engine.ingest_many(self.frames)
        engine = ContextEngine(self.path)
        self.assertEqual(engine.ingest_many(self.frames), [])
        self.assertEqual([(r["subject"], r["severity"], r["disposition"], r["evidence"])
                          for r in engine.decisions()], [
            ("PER-001", "HIGH", "alert", ["F001", "F011"]),
            ("PER-002", "INFO", "suppressed", ["F001", "F011"]),
            ("VEH-002", "CRITICAL", "alert", ["F025"]),
            ("DRONE-001", "WARNING", "alert", ["F026"]),
        ])

    def test_gap_and_same_zone_absence_block_alert(self):
        first, empty, last = deepcopy([self.frames[0], self.frames[9], self.frames[10]])
        empty["objects"] = []
        self.engine.ingest_many([first, empty, last])
        self.assertEqual(self.engine.decisions(), [])

    def test_only_night_seconds_count_and_offset_is_property_local(self):
        start = datetime(2026, 12, 7, 16, 28, tzinfo=timezone.utc)  # 21:58 IST
        for i, frame in enumerate(self.frames[:15]):
            frame["timestamp"] = (start + timedelta(seconds=30*i)).isoformat()
            self.engine.ingest(frame)
            if i < 14:
                self.assertEqual(self.engine.decisions(), [])
        self.assertEqual(self.engine.decisions()[0]["frame_id"], "F015")

    def test_guard_must_have_current_explicit_verification(self):
        self.engine.ingest_many(self.frames[:11])
        del self.frames[11]["objects"][1]["attributes"]["verified"]
        self.engine.ingest(self.frames[11])
        self.assertEqual([(r["disposition"], r["frame_id"]) for r in self.engine.decisions()
                          if r["subject"] == "PER-002"], [("suppressed", "F011"), ("alert", "F012")])

    def test_configurable_guard_and_dwell(self):
        engine = ContextEngine(self.path.with_name("alternate.db"),
                               policy=Policy(exempt_verified_guards=False, dwell_seconds=60))
        engine.ingest_many(self.frames[:3])
        self.assertEqual([(r["severity"], r["frame_id"]) for r in engine.decisions()],
                         [("HIGH", "F003"), ("HIGH", "F003")])
        with self.assertRaisesRegex(ValueError, "policy"):
            ContextEngine(engine.db_path)

    def test_battery_recovers_and_fires_independently_per_drone(self):
        for i, (drone, level) in enumerate([("A", 15), ("A", 16), ("A", 14), ("B", 12),
                                            ("A", 20), ("A", 15)]):
            frame = {**self.frames[i], "objects": [], "telemetry": {"battery": level, "drone_id": drone}}
            self.engine.ingest(frame)
        self.assertEqual([r["frame_id"] for r in self.engine.decisions()], ["F001", "F004", "F006"])

    def test_restricted_rearms_on_exit_and_requires_a_crossing(self):
        for i, action in enumerate(["observed", "entry", "entry", "exit", "entry"]):
            obj = {"track_id": "van", "action": action}
            self.engine.ingest({**self.frames[i], "zone": "Z03", "objects": [obj]})
        self.assertEqual([r["frame_id"] for r in self.engine.decisions()], ["F002", "F005"])

    def test_invalid_battery_rolls_back_track_frame_and_restricted_decision(self):
        frame = self.frames[24]
        with self.assertRaisesRegex(ValueError, "battery"):
            self.engine.ingest({**frame, "telemetry": {"battery": 101}})
        self.assertIsNone(self.engine.get_track("VEH-002"))
        self.assertEqual(self.engine.decisions(), [])
        self.engine.ingest(frame)
        self.assertEqual(self.engine.decisions()[0]["frame_id"], "F025")

    def test_old_database_backfill_preserves_context_events(self):
        self.engine.ingest_many(self.frames)
        expected = self.engine.decisions()

        with closing(sqlite3.connect(self.path)) as db:
            original = db.execute(
                "SELECT * FROM context_events"
            ).fetchall()

            for table in ("alert_config", "active_conditions", "decisions"):
                db.execute(f"DROP TABLE {table}")

            db.commit()

        self.assertEqual(ContextEngine(self.path).decisions(), expected)

        with closing(sqlite3.connect(self.path)) as db:
            actual = db.execute(
                "SELECT * FROM context_events"
            ).fetchall()

        self.assertEqual(actual, original)
