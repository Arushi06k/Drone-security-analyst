"""Warehouse footage fixtures. Each record represents one camera view."""
from datetime import datetime, timedelta, timezone

LOCAL = timezone(timedelta(hours=5, minutes=30))
ZONES = {
    "Z01": ("Main Gate", 0, 0),
    "Z02": ("Parking Area", 45, 10),
    "Z03": ("Warehouse", 75, 45),
    "Z04": ("Loading Bay", 70, 30),
    "Z05": ("Perimeter", 95, 5),
}


def tracked(track_id, action, **attributes):
    return dict(track_id=track_id, action=action, attributes=attributes)


def warehouse_observations():
    """Return fresh, timestamped observations with local simulated drone positions."""
    day = datetime(2026, 12, 7, tzinfo=LOCAL)
    rows = []

    def add(instant, zone, battery, caption, *objects):
        name, east_m, north_m = ZONES[zone]
        rows.append(dict(
            timestamp=instant.isoformat(), zone=zone, caption=caption, objects=list(objects),
            telemetry=dict(drone_id="DRONE-001", altitude=24, battery=battery,
                           east_m=east_m, north_m=north_m, location=name),
        ))

    # Identical observed behaviour lets us isolate the effect of verified identity.
    for seconds in range(60, 601, 30):
        add(day + timedelta(seconds=seconds), "Z01", 98 - seconds // 120,
            "Two people stand near the main gate.",
            tracked("PER-001", "stationary", type="person", verified=False),
            tracked("PER-002", "stationary", type="person", verified=True,
                    role="security_guard", on_duty=True))

    truck = dict(type="vehicle", model="Ford F150", color="blue")
    for hour, minute, zone, action, caption in [
        (9, 15, "Z01", "entry", "Blue Ford F150 crosses the main gate inbound."),
        (9, 19, "Z02", "parked", "Blue Ford F150 is parked in the parking area."),
        (9, 25, "Z01", "exit", "Blue Ford F150 crosses the main gate outbound."),
        (12, 0, "Z01", "entry", "Blue Ford F150 crosses the main gate inbound."),
    ]:
        add(day.replace(hour=hour, minute=minute), zone, 80 - (hour - 9),
            caption, tracked("VEH-001", action, **truck))

    van = dict(type="vehicle", model="delivery van", color="white")
    add(day.replace(hour=12, minute=4), "Z04", 72, "White van moves through the loading bay.",
        tracked("VEH-002", "moving", **van))
    add(day.replace(hour=12, minute=5), "Z03", 71, "White van crosses into the restricted warehouse.",
        tracked("VEH-002", "entry", **van))
    add(day.replace(hour=16, minute=30), "Z05", 15, "Perimeter view is clear.")
    return rows
