"""Generate replayable JSON and a human-readable frame-by-frame CSV."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path

from .scenarios import warehouse_observations


def generate_frames():
    rows = sorted(warehouse_observations(), key=lambda row: datetime.fromisoformat(row["timestamp"]))
    return [dict(frame_id=f"F{index:03}", **row) for index, row in enumerate(rows, start=1)]


def write_frames(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    frames = generate_frames()
    (directory / "simulated_observations.json").write_text(
        json.dumps(frames, indent=2) + "\n", encoding="utf-8"
    )
    with (directory / "simulated_observations.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(frames[0]))
        writer.writeheader()
        for frame in frames:
            writer.writerow({**frame, "objects": json.dumps(frame["objects"]),
                             "telemetry": json.dumps(frame["telemetry"])})
    return len(frames)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data"))
    directory = parser.parse_args().output_dir
    print(f"Wrote {write_frames(directory)} frames to {directory} (JSON and CSV).")
