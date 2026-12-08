import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from core.review import review
from core.spatial import in_polygon,Telemetry,validate_zones
from core.video_analyst import video_answer
from core.triage import explain
from core.alert_engine import Policy

class ExtensionTests(unittest.TestCase):
    def test_sensor_clip_zone_and_time(self):
        row=dict(source_video="v",zone="Z03",seconds=2,drone_id="D",battery=15,airborne=True)
        sensor=Telemetry([row],"v")
        self.assertEqual(sensor.match("Z03",2.5),row)
        for z,t in [("Z01",2),("Z03",1.99),("Z03",3.01)]:
            self.assertEqual(sensor.match(z,t),{})
        with self.assertRaises(ValueError):
            Telemetry([row],"other")

    def test_polygon_and_disposition(self):
        poly=[[0,0],[1,0],[1,.5],[0,.5]]
        self.assertTrue(in_polygon((.4,.2),validate_zones({"Z03":poly})["Z03"]))
        self.assertFalse(in_polygon((.4,.8),poly))
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"review.db"
            self.assertEqual(review(db,"a"),"Unreviewed")
            review(db,"a","Dismissed")
            self.assertEqual(review(db,"a"),"Dismissed")

    def test_risk_explanation_and_hard_rule(self):
        decision=dict(rule="restricted_entry",subject="T",disposition="alert",severity="CRITICAL")
        frame=dict(timestamp="2026-12-07T23:00:00+05:30",source_video="v",telemetry={"airborne":True})
        self.assertEqual(explain(decision,frame,[],Policy())["points"],65)
        self.assertEqual(decision["severity"],"CRITICAL")
        frame["clock_known"]=False
        self.assertEqual(explain(decision,frame,[],Policy())["points"],45)

    def test_grounded_clip_questions(self):
        report=json.loads((Path(__file__).resolve().parents[1]/"video_demo/verified/results.json").read_text())
        answer=video_answer("How many vehicles entered?",report)
        self.assertEqual(len(answer.evidence),2)
        self.assertIn("1 observed",answer.text)
        self.assertFalse(video_answer("Was there activity after 22:00?",report).evidence)

    def test_optional_night_policy_uses_clock_and_episode(self):
        from core.context_engine import ContextEngine
        with TemporaryDirectory() as tmp:
            engine=ContextEngine(Path(tmp)/"context.db")
            for i in range(4):
                engine.ingest(dict(frame_id=str(i),clock_known=i>0,presence_watch=True,source_video="v",
                                   timestamp=f"2026-12-07T22:00:0{i}+05:30",zone="Z03",
                                   objects=[dict(track_id="V",action="observed",attributes={"type":"vehicle"})]))
            self.assertEqual([(d["rule"],d["frame_id"]) for d in engine.decisions()],
                             [("after_hours_presence","1")])
