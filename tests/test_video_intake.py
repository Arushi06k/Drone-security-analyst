from io import BytesIO
from unittest import TestCase

import av
from PIL import Image
from core.video_intake import sample_video


class IntakeTests(TestCase):
    def test_actual_mp4_roundtrip(self):
        buf = BytesIO()
        with av.open(buf, "w", format="mp4") as container:
            stream = container.add_stream("mpeg4", rate=4)
            stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
            for i in range(10):
                frame = av.VideoFrame.from_image(Image.new("RGB", (64, 48), (i * 20, 0, 0)))
                for pkt in stream.encode(frame):
                    container.mux(pkt)
            for pkt in stream.encode():
                container.mux(pkt)
        samples = sample_video(buf.getvalue())
        self.assertEqual([(s.frame_number, s.seconds) for s in samples], [(1,0), (5,1), (9,2)])
        self.assertTrue(all(Image.open(BytesIO(s.jpeg)).size == (64, 48) for s in samples))

    def test_empty_and_invalid(self):
        with self.assertRaises(ValueError):
            sample_video(b"")
        with self.assertRaises(av.error.FFmpegError):
            sample_video(b"not a movie")
