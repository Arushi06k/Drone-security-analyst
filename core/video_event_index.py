"""Searchable evaluator view derived exclusively from a completed video run."""
from contextlib import closing
import json
import sqlite3

NAMES = {"first_seen":"First sighting","entry":"Entry","exit":"Exit","repeat_visit":"Repeat visit",
         "zone_changed":"Zone change","restricted_entry":"Restricted entry","perimeter_entry":"Perimeter entry",
         "wrong_way":"Wrong-way crossing","gate_loitering":"Gate loitering","low_battery":"Low battery",
         "after_hours_presence":"After-hours presence","stationary_vehicle":"Stationary vehicle"}


def describe(kind, subject, zone):
    verbs = {"first_seen":f"was first observed in {zone}", "zone_changed":f"moved into {zone}",
             "entry":f"entered {zone}", "exit":f"exited the monitored boundary at {zone}",
             "repeat_visit":f"returned for another visit at {zone}",
             "restricted_entry":f"crossed into restricted zone {zone}",
             "perimeter_entry":f"crossed the configured perimeter into {zone}"}
    return f"{subject} {verbs.get(kind, 'triggered the '+NAMES.get(kind,kind).lower()+' rule in '+zone)}"


def build_index(db_path, report):
    samples={s["frame"]:s for s in report["samples"]}
    records=[]
    crossings={(d["frame_id"],d["subject"]) for d in report["decisions"]
               if d["rule"] in ("restricted_entry","perimeter_entry")}
    def add(frame_id,subject,kind,severity,evidence):
        fid,zone=frame_id.split("/",1)
        sample=samples[fid]
        track=subject.removeprefix(report["source"]+"-")
        obj=next((o for o in sample["objects"] if o["track"]==track),None)
        label=obj["label"] if obj else "telemetry"
        name=f"{label.capitalize()} {track}" if obj else track
        records.append((sample["seconds"],label,track,NAMES.get(kind,kind.replace("_"," ").title()),
                        zone,severity,describe(kind,name,zone),json.dumps(list(dict.fromkeys(
                            f.split("/")[0] for f in evidence))),kind))
    for e in report["events"]:
        if e["kind"]=="entry" and (e["frame_id"],e["track_id"]) in crossings:
            continue
        add(e["frame_id"],e["track_id"],e["kind"],"",[e["frame_id"]])
    for d in report["decisions"]:
        add(d["frame_id"],d["subject"],d["rule"],d["severity"],d["evidence"])
    with closing(sqlite3.connect(db_path)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS video_event_index(seconds REAL,object TEXT,track TEXT,event TEXT,"
                   "zone TEXT,severity TEXT,description TEXT,evidence TEXT,kind TEXT)")
        db.execute("DELETE FROM video_event_index")
        db.executemany("INSERT INTO video_event_index VALUES(?,?,?,?,?,?,?,?,?)",records)
        for field in ("seconds","object","track","event"):
            db.execute(f"CREATE INDEX IF NOT EXISTS video_ix_{field} ON video_event_index({field})")


def query_events(db_path, start=0., end=float("inf"), object_name="", track="", event=""):
    where=["seconds BETWEEN ? AND ?"]
    values=[start,end]
    for col,value in [("object",object_name),("track",track),("event",event)]:
        if value:
            where.append(f"{col} = ?")
            values.append(value)
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory=sqlite3.Row
        rows=db.execute("SELECT * FROM video_event_index WHERE "+" AND ".join(where)+
                        " ORDER BY seconds,rowid",values)
        return [{**dict(r),"evidence":json.loads(r["evidence"])} for r in rows]


def incident_summary(rows, sample_count):
    alerts=[r for r in rows if r["severity"] in ("CRITICAL","HIGH","WARNING")]
    if alerts:
        rank={"CRITICAL":0,"HIGH":1,"WARNING":2}
        lead=min(alerts,key=lambda r:(rank[r["severity"]],r["seconds"]))
        extra=f", with {len(alerts)-1} other recorded alerts" if len(alerts)>1 else ""
        return (f"{lead['description']} at {lead['seconds']:.2f} s, triggering a "
                f"{lead['severity']} alert{extra}.",lead["evidence"])
    if rows:
        return f"Across {sample_count} sampled frames, the latest event was: {rows[-1]['description']} at {rows[-1]['seconds']:.2f} s; no alert was recorded.",rows[-1]["evidence"]
    return f"The {sample_count} sampled frames produced no indexed events or alerts.",[]
