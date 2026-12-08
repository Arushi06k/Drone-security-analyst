"""Sample uploaded MP4 video using its presentation timestamps."""
from dataclasses import dataclass
from fractions import Fraction
from io import BytesIO

import av


@dataclass(frozen=True)
class Sample:
    frame_number: int
    seconds: float
    jpeg: bytes


def sample_video(data):
    if not 0 < len(data) <= 64 * 1024 * 1024:
        raise ValueError("Choose a nonempty clip up to 64 MiB.")
    samples = []
    first = None
    next_second = 0
    previous = None
    with av.open(BytesIO(data), format="mov", options={"enable_drefs": "0"}) as source:
        if not source.streams.video:
            raise ValueError("The file has no video track.")
        stream = source.streams.video[0]
        for number, frame in enumerate(source.decode(stream), start=1):
            if number > 12000:
                raise ValueError("Use a shorter clip with fewer than 12,000 decoded frames.")
            if frame.pts is None or frame.time_base is None:
                raise ValueError("A frame has no presentation timestamp.")
            timestamp = Fraction(frame.pts) * frame.time_base
            if first is None:
                first = timestamp
            elapsed = timestamp - first
            if previous is not None and elapsed < previous:
                raise ValueError("Video timestamps move backwards.")
            previous = elapsed
            if elapsed >= 90:
                break
            if elapsed < next_second:
                continue
            next_second = int(elapsed) + 1
            ratio = min(1, 640 / max(frame.width, frame.height))
            thumbnail = frame.reformat(width=max(1, round(frame.width * ratio)),
                                       height=max(1, round(frame.height * ratio)), format="rgb24")
            output = BytesIO()
            thumbnail.to_image().save(output, format="JPEG", quality=80)
            samples.append(Sample(number, float(elapsed), output.getvalue()))
    if not samples:
        raise ValueError("No decodable video frames were found.")
    return samples
