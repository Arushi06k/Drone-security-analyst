"""Exercise operator workflows using Streamlit's script runner."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest
from ui_common import picture

ROOT = Path(__file__).resolve().parents[1]


def widget(widgets, label):
    return next(item for item in widgets if item.label == label)


class OperatorViews(TestCase):
    def test_patrol_playback_and_pause(self):
        app = AppTest.from_file(str(ROOT / "app.py")).run()
        widget(app.button, "Show full patrol").click().run()
        self.assertEqual(app.metric[0].value, "1 / 26")
        widget(app.button, "Pause").click().run()
        self.assertFalse(app.session_state.playing)
        widget(app.button, "Next frame").click().run()
        widget(app.button, "Previous").click().run()
        widget(app.button, "Resume").click().run()
        for position in range(2, 27):
            app.session_state.next_tick = 0
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, f"{position} / 26")
        self.assertEqual([m.value for m in app.metric[1:]], ["2","1","1"])
        self.assertFalse(app.session_state.playing)

    def test_saved_video_and_event_search(self):
        app = AppTest.from_file(str(ROOT / "views/video.py")).run(timeout=15)
        widget(app.selectbox, "Object class").select("car")
        widget(app.selectbox, "Track ID").select("T002")
        widget(app.selectbox, "Event type").select("Restricted entry")
        widget(app.number_input, "Events from (seconds)").set_value(6.0)
        widget(app.number_input, "Events through (seconds)").set_value(8.0)
        widget(app.text_input, "Ask about this video").set_value("How many vehicles entered?").run()
        self.assertFalse(app.exception)
        rows=widget(app.selectbox,"Inspect event").options
        self.assertEqual(len(rows),1)
        self.assertIn("7.00 s",rows[0])
        self.assertFalse(app.warning)
        self.assertEqual(app.metric[3].value,"1")

    def test_uploaded_video_survives_rerun(self):
        upload = Mock()
        data = (ROOT / "video_demo/car_entering.mp4").read_bytes()
        upload.getvalue.return_value = data
        upload.size = len(data)
        upload.name = "operator-test.mp4"
        def file_input(label, **_):
            return upload if label=="Fixed-camera MP4" else None
        with patch("streamlit.file_uploader", side_effect=file_input):
            app = AppTest.from_file(str(ROOT / "views/video.py")).run(timeout=20)
            widget(app.radio,"Footage").set_value("Upload MP4").run()
            self.assertFalse(app.metric)
            widget(app.button,"Analyze footage").click().run(timeout=120)
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[3].value,"1")
            widget(app.text_input,"Class, track ID or frame ID").set_value("T002").run()
            self.assertFalse(app.exception)
            self.assertFalse(app.warning)
            self.assertGreater(len(widget(app.selectbox,"Matching frames").options),0)

    def test_missing_and_corrupt_evidence(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"frame.jpg"
            panel=Mock()
            picture(panel,path,"Crossing")
            path.write_bytes(b"invalid JPEG")
            picture(panel,path,"Crossing")
            self.assertEqual(panel.warning.call_count,2)
            panel.image.assert_not_called()
