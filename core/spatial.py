"""Geometry and timestamp matching for operator-supplied scene context."""
from bisect import bisect_right
from math import isfinite

ZONES={"Z01","Z02","Z03","Z04","Z05"}


def in_polygon(point, vertices):
    x,y=point
    inside=False
    for a,b in zip(vertices,vertices[1:]+vertices[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:
            inside=not inside
    return inside


def validate_zones(zones):
    if not isinstance(zones,dict) or set(zones)-ZONES:
        raise ValueError("Use a JSON mapping from Z01–Z05 to polygon vertices.")
    for points in zones.values():
        if not isinstance(points,list) or not 3<=len(points)<=50:
            raise ValueError("Each polygon requires 3–50 vertices.")
        for pt in points:
            if not isinstance(pt,list) or len(pt)!=2 or any(type(v) not in (int,float) or not 0<=v<=1 for v in pt):
                raise ValueError("Vertices need two normalized coordinates.")
    return zones


class Telemetry:
    """Only match recent readings explicitly scoped to this clip and zone."""
    def __init__(self, rows, clip):
        self.by_zone={}
        for row in rows:
            if row.get("source_video")!=clip or row.get("zone") not in ZONES:
                raise ValueError("Telemetry must identify this clip hash prefix and monitored zone.")
            sec=row.get("seconds")
            if type(sec) not in (int,float) or not isfinite(sec) or sec<0:
                raise ValueError("Telemetry needs elapsed seconds on the clip timebase.")
            if not isinstance(row.get("drone_id"),str) or not row["drone_id"].strip():
                raise ValueError("Telemetry needs a drone ID.")
            if "battery" in row and (type(row["battery"]) not in (int,float) or not 0<=row["battery"]<=100):
                raise ValueError("Battery must be a percentage.")
            self.by_zone.setdefault(row["zone"],[]).append((sec,row))
        self.times={}
        for zone,items in self.by_zone.items():
            items.sort(key=lambda item:item[0])
            self.times[zone]=[i[0] for i in items]
            if len(set(self.times[zone]))!=len(items):
                raise ValueError("Use one reading per zone and timestamp.")

    def match(self, zone, sec):
        times=self.times.get(zone,[])
        i=bisect_right(times,sec)-1
        if i>=0 and sec-times[i]<=1.0:
            return self.by_zone[zone][i][1]
        return {}
