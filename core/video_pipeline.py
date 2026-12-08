"""Pixel inference, tracking, observation adaptation, and evidence retrieval."""
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
import json
import time
import av
from PIL import ImageDraw

from .alert_engine import Policy
from .context_engine import ContextEngine
from .video_tracks import Tracks, Gate, group, ByteAssociation
from .spatial import validate_zones, in_polygon, Telemetry
from contextlib import closing
import sqlite3
from .vision_detector import Detector


def analyze(data, directory, *, gate=Gate(), mode="warehouse", hz=6, confidence=.30,
            start=None, dwell=300, proximity=.07, model=None, association="bytetrack", zones_map=None, telemetry=None,
            forbidden_direction=None, presence_watch=False, on_progress=None):
    if not 0<len(data)<=64*1024**2 or not 1<=hz<=12 or not 0<confidence<=1:
        raise ValueError("Choose a nonempty MP4 up to 64 MiB and valid sampling settings.")
    if mode not in ("warehouse","perimeter") or dwell<=0 or not 0<proximity<=1:
        raise ValueError("Invalid scene settings.")
    if start is not None and start.utcoffset() is None:
        raise ValueError("Recording start must include its UTC offset.")
    folder=Path(directory)
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/"analysis.sqlite").exists():
        raise ValueError("Use an empty output directory for this analysis.")
    clip_id=sha256(data).hexdigest()[:12]
    polygons=validate_zones(zones_map or {})
    sensor=Telemetry(telemetry or [],clip_id)
    if association not in ("bytetrack","overlap") or forbidden_direction not in (None,"entry","exit"):
        raise ValueError("Invalid tracking or direction setting.")
    engine=ContextEngine(folder/"analysis.sqlite",max_gap_seconds=1.5/hz,
                         policy=Policy(dwell_seconds=dwell))
    if on_progress:
        on_progress("Loading the detector and tracker…")
    detector=model or Detector()
    tracker=Tracks(gate,gap=max(.8,1.5/hz))
    associator=ByteAssociation(hz,confidence) if association=="bytetrack" else None
    with closing(sqlite3.connect(engine.db_path)) as db,db:
        db.execute("CREATE TABLE sensor_samples(zone TEXT, seconds REAL, payload TEXT, PRIMARY KEY(zone,seconds))")
        db.executemany("INSERT INTO sensor_samples VALUES (?,?,?)",
            [(zone,sec,json.dumps(row)) for zone,items in sensor.by_zone.items() for sec,row in items])
    previous_zones={}
    trails={}
    samples=[]
    events=[]
    times=[]
    base=start or datetime(1970,1,1,tzinfo=timezone.utc)
    previous_pts=None
    next_tick=0
    with av.open(BytesIO(data),format="mov",options={"enable_drefs":"0"}) as container:
        if not container.streams.video:
            raise ValueError("No video stream.")
        for number,frame in enumerate(container.decode(video=0),1):
            if number>12000 or frame.width*frame.height>4096*2160:
                raise ValueError("Video exceeds decode budget.")
            if frame.pts is None or frame.time_base is None:
                raise ValueError("Missing presentation time.")
            pts=frame.pts*frame.time_base
            if previous_pts is None:
                origin=pts
            elif pts<previous_pts:
                raise ValueError("Nonmonotonic timestamps.")
            previous_pts=pts
            sec=float(pts-origin)
            if sec>=600:
                break
            if sec*hz+1e-8<next_tick:
                continue
            if len(samples)>=3600:
                raise ValueError("Select a lower sampling rate (3,600 analyzed-frame limit).")
            next_tick=int(sec*hz+1e-8)+1
            if on_progress and len(samples) % hz == 0:
                on_progress(f"Detecting and tracking · {sec:.1f} s into the clip")
            image=frame.to_image().convert("RGB")
            fid=f"{clip_id}-F{number:04}"
            then=time.perf_counter()
            detected=detector.detect(image,.11 if associator else confidence)
            times.append(time.perf_counter()-then)
            rows=tracker.update(associator.attach(detected) if associator else detected,sec,fid,image.size)
            restricted="Z03" if mode=="warehouse" else "Z05"
            zones={z:[] for z in dict.fromkeys(["Z01",restricted,"scene",*polygons,*sensor.by_zone])}
            for row in rows:
                # A gate-adjacent strip defines the monitored area on either side.
                zone="scene"
                if row["action"] in ("entry","exit") or (0<=row["along"]<=1 and abs(row["distance"])<=.20):
                    zone=restricted if row["side"]>0 or row["action"]=="exit" else "Z01"
                memberships=[z for z,p in polygons.items() if in_polygon(row["point"],p)]
                if memberships and not row["before"]:
                    zone=memberships[0]
                last=previous_zones.get(row["track"])
                if (last and last[1]==len(samples)-1 and not row["before"]
                        and zone in ("Z03","Z05") and zone in memberships and zone not in last[0]):
                    row["action"]="entry"
                    row["before"]=last[2]
                previous_zones[row["track"]]=(memberships,len(samples),fid)
                row["zones"]=memberships
                row["zone"]=zone
                key=f"{clip_id}-{row['track']}"
                attrs=dict(type=group(row["label"]),label=row["label"],box=row["box"],
                           confidence=row["confidence"],point=row["point"])
                if row["before"]:
                    attrs["crossing_evidence"]=[row["before"],fid]
                zones[zone].append(dict(track_id=key,action=row["action"],attributes=attrs))
            near=[]
            for a,b in combinations(rows,2):
                if group(a["label"])!=group(b["label"]):
                    from math import dist
                    if dist(a["point"],b["point"])<=proximity:
                        near.append([a["track"],b["track"]])
            for zone,objects in zones.items():
                obs=dict(frame_id=f"{fid}/{zone}",source_frame=fid,source_video=clip_id,
                         timestamp=(base+timedelta(seconds=sec)).isoformat(),clock_known=start is not None,
                         seconds=sec,zone=zone,objects=objects,forbidden_direction=forbidden_direction,
                         telemetry=sensor.match(zone,sec),presence_watch=presence_watch)
                events.extend(engine.ingest(obs))
            # Save source and overlay for each analyzed frame for reproducible review.
            image.save(folder/f"{fid}.jpg",quality=88)
            draw=ImageDraw.Draw(image)
            w,h=image.size
            draw.line([(gate.a[0]*w,gate.a[1]*h),(gate.b[0]*w,gate.b[1]*h)],fill="yellow",width=4)
            for z,polygon in polygons.items():
                vertices=[(x*w,y*h) for x,y in polygon]
                draw.line(vertices+[vertices[0]],fill="cyan",width=3)
                draw.text(vertices[0],z,fill="cyan",stroke_width=1,stroke_fill="black")
            for row in rows:
                trail=trails.setdefault(row["track"],[])
                trail.append((row["smooth"][0]*w,row["smooth"][1]*h))
                del trail[:-12]
                if len(trail)>1:
                    draw.line(trail,fill="deepskyblue",width=2)
                x,y,_,_=row["box"]
                draw.rectangle(row["box"],outline="lime",width=3)
                draw.text((x,max(0,y-17)),f"{row['track']} {row['label']} {row['confidence']:.2f}",
                          fill="white",stroke_fill="black",stroke_width=2)
                px,py=row["point"][0]*w,row["point"][1]*h
                draw.ellipse((px-4,py-4,px+4,py+4),fill="red")
            image.thumbnail((800,800))
            image.save(folder/f"{fid}-overlay.jpg",quality=82)
            samples.append(dict(frame=fid,number=number,seconds=sec,size=[w,h],objects=rows,near=near))
    if not samples:
        raise ValueError("No decoded frames.")
    report=dict(presence_watch=presence_watch,association=association,polygons=polygons,forbidden_direction=forbidden_direction,source=clip_id,gate=asdict(gate),mode=mode,hz=hz,confidence=confidence,
                clock=start.isoformat() if start else None,dwell=dwell,proximity=proximity,
                inference_seconds=sum(times),samples=samples,events=events,decisions=engine.decisions())
    # Export the sampled timeline with the same clip-relative timestamps shown in the UI.
    from fractions import Fraction
    from PIL import Image
    if on_progress:
        on_progress("Encoding annotated footage…")
    with av.open(str(folder/"annotated.mp4"),"w") as output:
        stream=output.add_stream("libx264",rate=hz)
        with Image.open(folder/(samples[0]["frame"]+"-overlay.jpg")) as first_img:
            stream.width,stream.height=[max(2,v-v%2) for v in first_img.size]
        stream.pix_fmt="yuv420p"
        stream.codec_context.time_base=Fraction(1,1000)
        for s in samples:
            with Image.open(folder/(s["frame"]+"-overlay.jpg")) as img:
                vf=av.VideoFrame.from_image(img.resize((stream.width,stream.height)))
            vf.pts=round(s["seconds"]*1000)
            vf.time_base=Fraction(1,1000)
            for packet in stream.encode(vf):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    from .video_event_index import build_index
    if on_progress:
        on_progress("Indexing events and saving evidence…")
    build_index(engine.db_path,report)
    (folder/"results.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report
