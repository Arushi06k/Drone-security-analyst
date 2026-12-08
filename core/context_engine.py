"""SQLite-backed context for chronological, structured simulated frames."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from . import alert_engine
from .triage import explain

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    frame_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS frames_by_time ON frames(timestamp);
CREATE TABLE IF NOT EXISTS tracks (
    track_id TEXT PRIMARY KEY, zone TEXT NOT NULL, state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tracks_by_zone ON tracks(zone);
CREATE TABLE IF NOT EXISTS frame_objects (
    track_id TEXT NOT NULL, frame_id TEXT NOT NULL REFERENCES frames(frame_id),
    PRIMARY KEY (track_id, frame_id)
);
CREATE TABLE IF NOT EXISTS context_events (
    sequence INTEGER PRIMARY KEY, frame_id TEXT NOT NULL REFERENCES frames(frame_id),
    track_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
    UNIQUE(frame_id, track_id, kind)
);
"""
ACTIONS = {"entry", "exit", "observed", "stationary", "moving", "parked", "breach"}


def _timestamp(value):
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return instant.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


class ContextEngine:
    """One property, one ordered feed, one SQLite file per replay."""

    def __init__(self, db_path, *, gate_zone="Z01", max_gap_seconds=60, policy=None):
        if not 0 < max_gap_seconds < float("inf"):
            raise ValueError("max_gap_seconds must be positive and finite")
        self.policy = policy or alert_engine.Policy()
        self.db_path = db_path
        self.gate_zone = gate_zone
        self.max_gap_seconds = max_gap_seconds
        with closing(self._connect()) as db:
            db.executescript(SCHEMA + alert_engine.SCHEMA)
            db.execute(
                "CREATE TABLE IF NOT EXISTS context_config "
                "(id INTEGER PRIMARY KEY CHECK(id = 1), settings TEXT NOT NULL)"
            )
            settings = _json([gate_zone, float(max_gap_seconds)])
            with db:
                db.execute("INSERT OR IGNORE INTO context_config VALUES (1, ?)", (settings,))
                saved = db.execute("SELECT settings FROM context_config WHERE id = 1").fetchone()
                if saved[0] != settings:
                    raise ValueError("use a new database for different context settings")

                self._initialize_alerts(db)

    def _initialize_alerts(self, db):
        settings = self.policy.serialized()
        saved = db.execute("SELECT settings FROM alert_config WHERE id=1").fetchone()
        if saved:
            if saved[0] != settings:
                raise ValueError("use a fresh replay database for a different alert policy")
            return
        # Older databases contain frames and context only. Reconstruct historical
        # snapshots in a scratch connection without changing the original tracks.
        with closing(sqlite3.connect(":memory:")) as scratch:
            scratch.executescript(SCHEMA)
            for (payload,) in db.execute("SELECT payload FROM frames ORDER BY timestamp,rowid"):
                frame = json.loads(payload)
                observations, _ = self._advance(scratch, frame, frame["timestamp"])
                alert_engine.evaluate(db, self.policy, frame, observations, self.gate_zone)
        db.execute("INSERT INTO alert_config VALUES (1,?)", (settings,))

    def decisions(self):
        """Chronological alerts and guard exemption records with evidence IDs."""
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT d.rule,d.subject,d.disposition,d.severity,d.frame_id,f.timestamp,"
                "d.reason,d.recommendation,d.evidence,f.payload AS source_payload,d.id AS decision_id FROM decisions d "
                "JOIN frames f ON f.frame_id=d.frame_id ORDER BY f.timestamp,d.id"
            )
            results=[]
            for row in rows:
                item=dict(row)
                frame=json.loads(item.pop("source_payload"))
                item.pop("decision_id")
                item["evidence"]=json.loads(item["evidence"])
                events=[json.loads(e[0]) for e in db.execute(
                    "SELECT e.payload FROM context_events e JOIN frames f ON f.frame_id=e.frame_id "
                    "WHERE e.track_id=? AND e.kind='repeat_visit' AND f.timestamp<=?",
                    (item["subject"],item["timestamp"]))]
                item["triage"]=explain(item,frame,events,self.policy)
                results.append(item)
            return results

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def ingest_many(self, frames):
        """Sort a batch by instant, preserving input order for equal instants."""
        return [
            event
            for frame in sorted(frames, key=lambda row: _timestamp(row["timestamp"]))
            for event in self.ingest(frame)
        ]

    def ingest(self, frame):
        """Commit one frame and return its newly derived context events."""
        frame_id = frame["frame_id"]
        zone = frame["zone"]
        timestamp = _timestamp(frame["timestamp"])
        objects = frame["objects"]
        if any(not isinstance(value, str) or not value.strip() for value in (frame_id, zone)):
            raise ValueError("frame_id and zone must be nonblank strings")
        if not isinstance(objects, list):
            raise ValueError("objects must be a list")
        seen = set()
        for obj in objects:
            track_id = obj["track_id"]
            if not isinstance(track_id, str) or not track_id.strip() or track_id in seen:
                raise ValueError("each object must have a distinct nonblank track_id")
            if obj.get("action", "observed") not in ACTIONS:
                raise ValueError("unsupported object action")
            if not isinstance(obj.get("attributes", {}), dict):
                raise ValueError("attributes must be an object")
            seen.add(track_id)

        payload = _json({**frame, "timestamp": timestamp})
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute("SELECT payload FROM frames WHERE frame_id = ?", (frame_id,)).fetchone()
            if saved:
                if saved[0] != payload:
                    raise ValueError(f"conflicting payload for frame {frame_id}")
                return []
            latest = db.execute("SELECT MAX(timestamp) FROM frames").fetchone()[0]
            if latest and timestamp < latest:
                raise ValueError("unseen frames must arrive in chronological order")
            db.execute("INSERT INTO frames VALUES (?, ?, ?)", (frame_id, timestamp, payload))

            observations, events = self._advance(db, frame, timestamp)
            db.executemany("INSERT INTO frame_objects VALUES (?, ?)",
                           [(obj["track_id"], frame_id) for obj, _ in observations])
            for event in events:
                db.execute(
                    "INSERT INTO context_events(frame_id, track_id, kind, payload) VALUES (?, ?, ?, ?)",
                    (frame_id, event["track_id"], event["kind"], _json(event)),
                )
            alert_engine.evaluate(db, self.policy, frame, observations, self.gate_zone)
            return events

    def _advance(self, db, frame, timestamp):
        zone, frame_id, objects = frame["zone"], frame["frame_id"], frame["objects"]
        seen = {obj["track_id"] for obj in objects}
        for track_id, raw in db.execute(
            "SELECT track_id, state FROM tracks WHERE zone = ?", (zone,)
        ).fetchall():
            if track_id not in seen:
                state = json.loads(raw)
                if state["presence_start"] is not None:
                    state.update(presence_start=None, presence_seconds=0.0, stationary_start=None,
                                 stationary_seconds=0.0, presence_frame_id=None,
                                 stationary_frame_id=None)
                    self._save(db, track_id, state)

        observations = []
        events = []
        for obj in objects:
            track_id = obj["track_id"]
            saved = db.execute("SELECT state FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
            state = json.loads(saved[0]) if saved else None
            state, kinds = self._observe(state, obj, zone, timestamp, frame_id)
            self._save(db, track_id, state)
            observations.append((obj, state))
            for kind in kinds:
                events.append(dict(kind=kind, frame_id=frame_id, track_id=track_id,
                                   timestamp=timestamp, zone=zone, entries=state["entries"],
                                   exits=state["exits"]))
        return observations, events

    def _observe(self, state, obj, zone, timestamp, frame_id):
        action = obj.get("action", "observed")
        instant = datetime.fromisoformat(timestamp)
        kinds = []
        if state is None:
            state = dict(first_seen=timestamp, last_seen=timestamp, zone=zone, zone_history=[],
                         attributes={}, gate_state="unknown", entries=0, exits=0,
                         presence_start=None, stationary_start=None, presence_frame_id=None,
                         stationary_frame_id=None)
            kinds.append("first_seen")
        zone_changed = state["zone"] != zone
        if zone_changed:
            kinds.append("zone_changed")
        if zone_changed or not state["zone_history"]:
            state["zone_history"].append(dict(zone=zone, timestamp=timestamp, frame_id=frame_id))
        gap = (instant - datetime.fromisoformat(state["last_seen"])).total_seconds()
        continuous = not zone_changed and gap <= self.max_gap_seconds
        for name, active in (("presence", action != "exit"), ("stationary", action == "stationary")):
            start_key = f"{name}_start"
            frame_key = f"{name}_frame_id"
            if not active:
                state[start_key] = state[frame_key] = None
            elif not (continuous and state[start_key]):
                state[start_key], state[frame_key] = timestamp, frame_id
            start = state[start_key]
            state[f"{name}_seconds"] = (
                (instant - datetime.fromisoformat(start)).total_seconds() if start else 0.0
            )

        if zone == self.gate_zone or obj.get("attributes", {}).get("crossing_evidence"):
            if action == "entry" and state["gate_state"] != "inside":
                state["entries"] += 1
                state["gate_state"] = "inside"
                kinds.append("entry")
                if state["entries"] > 1:
                    kinds.append("repeat_visit")
            elif action == "exit" and state["gate_state"] != "outside":
                state["exits"] += 1
                state["gate_state"] = "outside"
                kinds.append("exit")
        state["attributes"].update(obj.get("attributes", {}))
        state.update(zone=zone, last_seen=timestamp, last_frame_id=frame_id, last_action=action)
        return state, kinds

    @staticmethod
    def _save(db, track_id, state):
        db.execute(
            "INSERT INTO tracks VALUES (?, ?, ?) ON CONFLICT(track_id) DO UPDATE "
            "SET zone = excluded.zone, state = excluded.state",
            (track_id, state["zone"], _json(state)),
        )

    def get_track(self, track_id):
        """Return the latest track snapshot, or None for an unseen ID."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT state FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
        return json.loads(row[0]) if row else None
