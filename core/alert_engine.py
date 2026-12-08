"""Warehouse alert policy. The caller owns the SQLite frame transaction."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json

SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_config(id INTEGER PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions(
    id INTEGER PRIMARY KEY, rule TEXT NOT NULL, subject TEXT NOT NULL,
    episode TEXT NOT NULL, disposition TEXT NOT NULL, severity TEXT NOT NULL,
    frame_id TEXT NOT NULL REFERENCES frames(frame_id), reason TEXT NOT NULL,
    recommendation TEXT NOT NULL, evidence TEXT NOT NULL,
    UNIQUE(rule,subject,episode,disposition)
);
CREATE TABLE IF NOT EXISTS active_conditions(
    rule TEXT NOT NULL, subject TEXT NOT NULL, episode TEXT NOT NULL,
    PRIMARY KEY(rule,subject)
);
"""


@dataclass(frozen=True)
class Policy:
    dwell_seconds: int = 300
    night_start_hour: int = 22
    night_end_hour: int = 6
    utc_offset_minutes: int = 330
    restricted_zone: str = "Z03"
    exempt_verified_guards: bool = True
    low_battery: int = 15
    battery_recovered: int = 20

    def __post_init__(self):
        numbers = (self.dwell_seconds, self.night_start_hour, self.night_end_hour,
                   self.utc_offset_minutes, self.low_battery, self.battery_recovered)
        if any(type(value) is not int for value in numbers):
            raise ValueError("policy thresholds must be integers")
        if not 0 <= self.night_end_hour < self.night_start_hour < 24 or self.dwell_seconds <= 0:
            raise ValueError("use an overnight window and a positive dwell threshold")
        if not 0 <= self.low_battery < self.battery_recovered <= 100:
            raise ValueError("invalid battery thresholds")
        if abs(self.utc_offset_minutes) >= 1440 or type(self.exempt_verified_guards) is not bool:
            raise ValueError("invalid offset or guard setting")
        if not isinstance(self.restricted_zone, str) or not self.restricted_zone.strip():
            raise ValueError("restricted zone must be a nonempty string")

    def serialized(self):
        return json.dumps(asdict(self), sort_keys=True)


def _record(db, rule, subject, episode, frame_id, severity, reason, recommendation,
            evidence, disposition="alert"):
    db.execute(
        """INSERT INTO decisions(rule,subject,episode,disposition,severity,frame_id,
           reason,recommendation,evidence) VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(rule,subject,episode,disposition) DO NOTHING""",
        (rule, subject, episode, disposition, severity, frame_id, reason, recommendation,
         json.dumps(list(dict.fromkeys(evidence)))),
    )


def _latch(db, rule, subject, frame_id):
    return db.execute("INSERT INTO active_conditions VALUES (?,?,?) "
                      "ON CONFLICT(rule,subject) DO NOTHING", (rule, subject, frame_id)).rowcount


def _clear(db, rule, subject):
    db.execute("DELETE FROM active_conditions WHERE rule=? AND subject=?", (rule, subject))


def _loiter(db, policy, frame, obj, state, gate_zone):
    if frame.get("clock_known") is False or frame["zone"] != gate_zone or state["attributes"].get("type") != "person":
        return
    if not state["stationary_start"]:
        return
    local = timezone(timedelta(minutes=policy.utc_offset_minutes))
    now = datetime.fromisoformat(frame["timestamp"]).astimezone(local)
    if policy.night_end_hour <= now.hour < policy.night_start_hour:
        return
    window = now.replace(hour=policy.night_start_hour, minute=0, second=0, microsecond=0)
    if now.hour < policy.night_end_hour:
        window -= timedelta(days=1)
    start = max(window, datetime.fromisoformat(state["stationary_start"]))
    seconds = (now - start).total_seconds()
    if seconds < policy.dwell_seconds:
        return
    # Identity and duty evidence must be present together on the triggering frame.
    attrs = obj.get("attributes", {})
    exempt = (policy.exempt_verified_guards and attrs.get("verified") is True
              and attrs.get("role") == "security_guard" and attrs.get("on_duty") is True)
    first, trigger = state["stationary_frame_id"], frame["frame_id"]
    reason = f"Stationary at {gate_zone} for {seconds:g} after-hours seconds."
    if exempt:
        reason += " Current frame verifies an on-duty security guard."
    _record(db, "gate_loitering", obj["track_id"], json.dumps([first, window.date().isoformat()]),
            trigger, "INFO" if exempt else "HIGH", reason,
            "Retain the verification record." if exempt else "Review the gate frames and verify with site security.",
            [first, trigger], "suppressed" if exempt else "alert")


def evaluate(db, policy, frame, observations, gate_zone):
    fid = frame["frame_id"]
    for obj, state in observations:
        _loiter(db, policy, frame, obj, state, gate_zone)
        subject = obj["track_id"]
        attrs = obj.get("attributes", {})
        evidence = attrs.get("crossing_evidence", [fid])
        if (frame.get("presence_watch") and frame.get("clock_known") and frame["zone"]==policy.restricted_zone
                and obj.get("action")!="exit"):
            local=datetime.fromisoformat(frame["timestamp"]).astimezone(timezone(timedelta(minutes=policy.utc_offset_minutes)))
            if local.hour>=policy.night_start_hour or local.hour<policy.night_end_hour:
                window_date=(local-timedelta(hours=policy.night_end_hour)).date().isoformat()
                episode=json.dumps([window_date,state["presence_frame_id"]])
                _record(db,"after_hours_presence",subject,episode,fid,"INFO",
                        "Observed in the monitored restricted zone during configured night hours.",
                        "Review the site schedule and access permission.",[fid])

        if (frame.get("forbidden_direction") and attrs.get("crossing_evidence")
                and obj.get("action")==frame["forbidden_direction"]):
            _record(db,"wrong_way",subject,fid,fid,"HIGH",
                    "Tracked object crossed in the configured prohibited direction.",
                    "Inspect the directional crossing evidence.",evidence)
        if frame.get("source_video") and frame["zone"] == "Z05" and obj.get("action") == "entry":
            _record(db, "perimeter_entry", subject, fid, fid, "HIGH",
                    "Tracked object crossed the configured perimeter inward.",
                    "Inspect both sides of the crossing.", evidence)
        if (frame.get("source_video") and frame["zone"] == policy.restricted_zone
                and attrs.get("type") == "vehicle" and state["stationary_seconds"] >= policy.dwell_seconds):
            _record(db, "stationary_vehicle", subject, state["stationary_frame_id"], fid, "WARNING",
                    f"Vehicle stationary for {state['stationary_seconds']:g} seconds inside the monitored area.",
                    "Check local parking authorization.", [state["stationary_frame_id"], fid])
        if frame["zone"] != policy.restricted_zone or obj.get("action") == "exit":
            _clear(db, "restricted_entry", subject)
        elif obj.get("action") == "entry" and _latch(db, "restricted_entry", subject, fid):
            _record(db, "restricted_entry", subject, fid, fid, "CRITICAL",
                    f"Explicit entry into restricted zone {frame['zone']}.",
                    "Review the crossing frame and verify access authorization.", evidence)

    telemetry = frame.get("telemetry", {})
    if "battery" not in telemetry:
        return
    level = telemetry["battery"]
    if type(level) not in (float, int) or not 0 <= level <= 100:
        raise ValueError("battery must be a percentage between 0 and 100")
    drone = telemetry.get("drone_id", "feed-drone")
    if not isinstance(drone, str) or not drone.strip():
        raise ValueError("drone_id must be a nonblank string")
    if level >= policy.battery_recovered:
        _clear(db, "low_battery", drone)
    elif level <= policy.low_battery and _latch(db, "low_battery", drone, fid):
        _record(db, "low_battery", drone, fid, fid, "WARNING",
                f"Battery is {level:g}% (warning threshold {policy.low_battery}%).",
                "Ask the operator to review return-to-dock status.", [fid])
