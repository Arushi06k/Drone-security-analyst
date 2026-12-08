import csv
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.context_engine import ContextEngine
from simulator.generator import generate_frames, write_frames


class SimulatorTests(unittest.TestCase):
    def test_reproducible_in_order_with_offsets_and_unique_ids(self):
        frames = generate_frames()
        self.assertEqual(generate_frames(), frames)
        times = [datetime.fromisoformat(f["timestamp"]) for f in frames]
        self.assertTrue(all(t.utcoffset() is not None for t in times))
        self.assertEqual(times, sorted(times))
        self.assertEqual(len({f["frame_id"] for f in frames}), len(frames))

    def test_guard_and_unknown_have_identical_dwell(self):
        with TemporaryDirectory() as folder:
            engine = ContextEngine(Path(folder) / "context.sqlite")
            for frame in generate_frames():
                engine.ingest(frame)
                if frame["timestamp"].endswith("00:10:00+05:30"):
                    break
            stranger, guard = (engine.get_track(key) for key in ("PER-001", "PER-002"))
            self.assertEqual(stranger["stationary_seconds"], 540)
            self.assertEqual(guard["stationary_seconds"], 540)
            self.assertFalse(stranger["attributes"]["verified"])
            self.assertTrue(guard["attributes"]["verified"] and guard["attributes"]["on_duty"])
            self.assertEqual(guard["attributes"]["role"], "security_guard")

    def test_truck_visits_and_replay(self):
        with TemporaryDirectory() as folder:
            engine = ContextEngine(Path(folder) / "context.sqlite")
            events = engine.ingest_many(generate_frames())
            truck = engine.get_track("VEH-001")
            self.assertEqual((truck["entries"], truck["exits"]), (2, 1))
            self.assertEqual([e["track_id"] for e in events if e["kind"] == "repeat_visit"], ["VEH-001"])
            self.assertEqual(engine.ingest_many(generate_frames()), [])

    def test_restricted_crossing_and_telemetry_only_frame(self):
        frames = generate_frames()
        van = [(f["zone"], o["action"]) for f in frames for o in f["objects"] if o["track_id"] == "VEH-002"]
        self.assertEqual(van, [("Z04", "moving"), ("Z03", "entry")])
        low = [f for f in frames if f["telemetry"]["battery"] <= 15]
        self.assertEqual(len(low), 1)
        self.assertEqual(low[0]["objects"], [])
        self.assertEqual(low[0]["telemetry"]["drone_id"], "DRONE-001")

    def test_exports_match_replay(self):
        with TemporaryDirectory() as folder:
            count = write_frames(folder)
            directory = Path(folder)
            frames = json.loads((directory / "simulated_observations.json").read_text())
            with (directory / "simulated_observations.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            for row in rows:
                for field in ("objects", "telemetry"):
                    row[field] = json.loads(row[field])
            self.assertEqual(count, len(rows))
            self.assertEqual(frames, rows)
            self.assertEqual(frames, generate_frames())
