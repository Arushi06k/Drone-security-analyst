from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest
from core.video_tracks import Gate, Tracks
from core.video_pipeline import analyze
from core.context_engine import ContextEngine
from core.alert_engine import Policy
from core.vision_detector import iou

ROOT=Path(__file__).resolve().parents[1]


def box(y,label="car",x=50):
    return dict(class_id=2,label=label,confidence=.9,box=[x-15,y-30,x+15,y])


def track_sequence(ys,x=50):
    tracker=Tracks(Gate((.2,.5),(.8,.5),1,.01))
    return [tracker.update([box(y,x=x)] if y else [],i/10,str(i),(100,100))
            for i,y in enumerate(ys)]


class VideoTests(unittest.TestCase):
    def test_entry_exit_reentry_and_dedup(self):
        rows=track_sequence([45,48,50,53,55,58,53,47,45,53])
        actions=[o["action"] for s in rows for o in s if o["before"]]
        self.assertEqual(actions,["entry","exit","entry"])
        self.assertEqual(len({o["track"] for s in rows for o in s}),1)

    def test_missing_and_negative_cases(self):
        for ys,x in [([55,57],50),([40,45,48],50),([45,None,54],50),([45,55],90)]:
            self.assertFalse(any(o["before"] for s in track_sequence(ys,x) for o in s))
        self.assertEqual(iou([0,0,1,1],[2,2,3,3]),0)

    def test_dwell_time_and_guard_criteria(self):
        a=dict(type="person",label="person")
        with TemporaryDirectory() as td:
            for known,num in [(True,1),(False,0)]:
                engine=ContextEngine(Path(td)/f"{known}.db",policy=Policy(dwell_seconds=2),max_gap_seconds=1.1)
                for i in range(4):
                    engine.ingest(dict(frame_id=str(i),source_video="test",zone="Z01",clock_known=known,
                        timestamp=f"2026-12-07T00:01:0{i}+05:30",objects=[
                          dict(track_id="test-T001",action="stationary",attributes=a)]))
                self.assertEqual(len(engine.decisions()),num)

    def test_stationary_vehicle_inside(self):
        with TemporaryDirectory() as td:
            engine=ContextEngine(Path(td)/"run.db",policy=Policy(dwell_seconds=2))
            for i in range(5):
                engine.ingest(dict(source_video="test",frame_id=str(i),zone="Z03",clock_known=False,
                    timestamp=f"1970-01-01T00:00:0{i}+00:00",
                    objects=[dict(track_id="V",action="stationary",attributes={"type":"vehicle"})]))
            self.assertEqual([d["rule"] for d in engine.decisions()],["stationary_vehicle"])

    def test_perimeter_crossing_and_proximity_controlled(self):
        # Use the actual decoder and adapter with controlled model outputs to isolate geometry.
        class Scripted:
            def __init__(self):
                self.i=0
            def detect(self,image,confidence):
                self.i+=1
                y=min(390,315+self.i*9)
                return [dict(box=[375,y-140,575,y],label="person",class_id=0,confidence=.9),
                        dict(box=[415,y-140,615,y],label="car",class_id=2,confidence=.9)]
        with TemporaryDirectory() as td:
            r=analyze((ROOT/"video_demo/car_entering.mp4").read_bytes(),td,model=Scripted(),hz=1,
                      mode="perimeter",gate=Gate((.1,.5),(.9,.5),1))
            self.assertEqual([d["rule"] for d in r["decisions"]],["perimeter_entry"]*2)
            self.assertTrue(any(s["near"] for s in r["samples"]))
            self.assertEqual(len({o["track"] for s in r["samples"] for o in s["objects"]}),2)

    def test_real_warehouse_detector_and_evidence(self):
        with TemporaryDirectory() as td:
            r=analyze((ROOT/"video_demo/car_entering.mp4").read_bytes(),td)
            self.assertEqual(len(r["samples"]),60)
            self.assertEqual(len(r["decisions"]),1)
            d=r["decisions"][0]
            self.assertEqual(d["rule"],"restricted_entry")
            self.assertEqual(len(d["evidence"]),2)
            for fid in d["evidence"]:
                self.assertTrue((Path(td)/(fid+".jpg")).is_file())
            self.assertTrue(any(e["kind"]=="entry" for e in r["events"]))
            with closing(sqlite3.connect(Path(td) / "analysis.sqlite")) as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM decisions").fetchone()[0],
                    1
                )
            self.assertEqual(r["clock"],None)
