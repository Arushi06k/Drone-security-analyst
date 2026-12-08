"""Clip-local tracking and finite directed gate geometry, in normalized image coordinates."""
from dataclasses import dataclass
from math import dist, hypot
from .vision_detector import iou


@dataclass(frozen=True)
class Gate:
    a: tuple = (.38,.565)
    b: tuple = (.79,.755)
    inside_sign: int = -1
    deadband: float = .009

    def __post_init__(self):
        if any(not 0<=v<=1 for v in (*self.a,*self.b)) or dist(self.a,self.b)<.03 or self.inside_sign not in (-1,1):
            raise ValueError("Choose distinct gate endpoints and an inside direction.")

    def coords(self, p):
        x,y = self.b[0]-self.a[0],self.b[1]-self.a[1]
        u,v = p[0]-self.a[0],p[1]-self.a[1]
        return (x*v-y*u)*self.inside_sign/hypot(x,y),(x*u+y*v)/(x*x+y*y)


def group(label):
    return "vehicle" if label != "person" else "person"


class Tracks:
    def __init__(self, gate, gap=0.8, stationary_radius=.016):
        self.gate, self.gap, self.radius = gate,gap,stationary_radius
        self.live = {}
        self.counter = 0

    def update(self, detections, sec, frame_id, size):
        w,h = size
        self.live = {k:t for k,t in self.live.items() if sec-t["sec"] <= self.gap}
        # Associate the strongest overlapping pairs first, one observation per ID.
        pairs = sorted(((iou(t["box"],d["box"]),k,j)
                        for k,t in self.live.items() for j,d in enumerate(detections)
                        if group(t["label"])==group(d["label"])), reverse=True)
        matched, used = {},set()
        for score,k,j in pairs:
            if score>=.20 and k not in used and j not in matched:
                matched[j]=k
                used.add(k)
        rows = []
        for j,d in enumerate(detections):
            key = d.get("assigned", matched.get(j))
            x1,y1,x2,y2 = d["box"]
            point = ((x1+x2)/(2*w),y2/h)
            if key is None:
                self.counter+=1
                key=f"T{self.counter:03}"
            if key not in self.live:
                self.live[key] = dict(side=0,anchor=point)
            t=self.live[key]
            distance,along=self.gate.coords(point)
            side = 1 if distance>self.gate.deadband else -1 if distance < -self.gate.deadband else 0
            action = "observed"
            if "sec" in t:
                if dist(point,t["anchor"])>self.radius:
                    action="moving"
                    t["anchor"]=point
                elif t.get("seen_previous",False):
                    action="stationary"
            before=None
            if side:
                if t["side"] and t["side"]!=side and t.get("seen_previous",False):
                    prev_distance,prev_along=self.gate.coords(t["stable_point"])
                    fraction=prev_distance/(prev_distance-distance)
                    intersection=prev_along+fraction*(along-prev_along)
                    if 0<=intersection<=1:
                        action="entry" if side>0 else "exit"
                        before=t["stable_frame"]
                t.update(side=side,stable_point=point,stable_frame=frame_id)
            old=t.get("smooth",point)
            smooth=tuple(.65*now+.35*prior for now,prior in zip(point,old))
            t.update(sec=sec,box=d["box"],label=d["label"],smooth=smooth)
            rows.append(dict(**d,track=key,point=point,smooth=smooth,side=t["side"],along=along,
                             distance=distance,action=action,before=before))
        now={r["track"] for r in rows}
        for k,t in self.live.items():
            t["seen_previous"]=k in now
            if k not in now:
                t["side"]=0
                t["anchor"]=((t["box"][0]+t["box"][2])/(2*w),t["box"][3]/h)
        return rows


class ByteAssociation:
    """Two class-grouped ByteTrack instances and per-session external ID remapping."""
    def __init__(self,hz,confidence):
        import supervision as sv
        self.sv=sv
        self.groups={g:sv.ByteTrack(track_activation_threshold=confidence,frame_rate=hz,
                                   lost_track_buffer=30) for g in ("person","vehicle")}
        self.keys={}

    def attach(self,rows):
        import numpy as np
        out=[]
        for g,tracker in self.groups.items():
            subset=[o for o in rows if group(o["label"])==g]
            batch=self.sv.Detections(xyxy=np.array([o["box"] for o in subset],float).reshape(-1,4),
                confidence=np.array([o["confidence"] for o in subset],float),
                class_id=np.array([o["class_id"] for o in subset],int),
                data={"index":np.arange(len(subset))})
            found=tracker.update_with_detections(batch)
            for i,external in zip(found.data.get("index",[]),found.tracker_id):
                external=(g,int(external))
                if external not in self.keys:
                    self.keys[external]=f"T{len(self.keys)+1:03}"
                out.append(dict(**subset[int(i)],assigned=self.keys[external]))
        return out
