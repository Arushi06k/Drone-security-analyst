"""Read a prefix of the warehouse replay from its own temporary database."""
from contextlib import closing
from datetime import datetime, time, timezone, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from core.alert_engine import Policy
from core.context_engine import ContextEngine

IST = timezone(timedelta(hours=5, minutes=30))


def clock(timestamp):
    return datetime.fromisoformat(timestamp).astimezone(IST).strftime("%H:%M:%S")


def snapshot(frames):
    policy_path = Path(__file__).with_name("config") / "alert_rules.json"
    policy = Policy(**json.loads(policy_path.read_text(encoding="utf-8")))
    with TemporaryDirectory() as temp:
        path = Path(temp) / "session.sqlite"
        engine = ContextEngine(path, policy=policy)
        events = engine.ingest_many(frames)
        with closing(sqlite3.connect(path)) as db:
            indexed = [json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM frames ORDER BY timestamp,rowid"
            )]
        return indexed, events, engine.decisions()


def search(frames, query, start=time.min, end=time.max):
    query = query.strip().casefold()
    results = []
    for frame in frames:
        observed = datetime.fromisoformat(frame["timestamp"]).astimezone(IST).time()
        text = " ".join([frame["frame_id"], frame["zone"], frame["caption"],
                         *(obj["track_id"] for obj in frame["objects"])])
        if start <= observed <= end and query in text.casefold():
            results.append(frame)
    return results
