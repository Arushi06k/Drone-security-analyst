"""Transparent, illustrative operator ordering. The policy severity remains authoritative."""
from datetime import datetime,timedelta,timezone


def explain(row, frame, events, policy):
    signals=[]
    points={"restricted_entry":40,"perimeter_entry":40,"wrong_way":30,"low_battery":30,
            "gate_loitering":20,"stationary_vehicle":20}
    rule=row["rule"]
    if rule in points:
        signals.append([rule,points[rule]])
    if frame.get("clock_known",True):
        hour=datetime.fromisoformat(frame["timestamp"]).astimezone(
            timezone(timedelta(minutes=policy.utc_offset_minutes))).hour
        if hour>=policy.night_start_hour or hour<policy.night_end_hour:
            signals.append(["after_hours",20])
    if any(e["track_id"]==row["subject"] and e["kind"]=="repeat_visit" for e in events):
        signals.append(["repeat_visit",10])
    if frame.get("source_video") and frame.get("telemetry",{}).get("airborne") is True:
        signals.append(["matched_airborne_monitoring",5])
    return dict(points=0 if row["disposition"]=="suppressed" else sum(s[1] for s in signals),
                factors=signals,exempt=row["disposition"]=="suppressed")
