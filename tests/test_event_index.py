import json
from pathlib import Path
import tempfile
import unittest
from core.video_event_index import build_index,query_events,incident_summary


class EventIndexTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db=Path(self.folder.name)/"index.sqlite"
        self.directory=Path(__file__).resolve().parents[1]/"video_demo/verified"
        self.report=json.loads((self.directory/"results.json").read_text())
        build_index(self.db,self.report)

    def test_combined_filters_and_linked_source(self):
        rows=query_events(self.db,6,8,"car","T002","Restricted entry")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["seconds"],7)
        for fid in rows[0]["evidence"]:
            self.assertTrue((self.directory/(fid+".jpg")).is_file())
        self.assertEqual(query_events(self.db,6,8,"truck"),[])

    def test_inclusive_boundaries_and_rebuild(self):
        before=query_events(self.db,7,7)
        self.assertEqual([r["kind"] for r in before].count("restricted_entry"),1)
        self.assertNotIn("entry",[r["kind"] for r in before])
        build_index(self.db,self.report)
        self.assertEqual(before,query_events(self.db,7,7))

    def test_summary_and_no_alert_paths(self):
        rows=query_events(self.db)
        text,ids=incident_summary(rows,60)
        self.assertEqual(text,"Car T002 crossed into restricted zone Z03 at 7.00 s, triggering a CRITICAL alert.")
        self.assertEqual(len(ids),2)
        self.assertIn("no alert",incident_summary([r for r in rows if not r["severity"]],60)[0])
        self.assertEqual(incident_summary([],0)[1],[])
