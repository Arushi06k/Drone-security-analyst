"""Analyze the bundled clip or an uploaded fixed-camera MP4."""
from datetime import datetime
from io import BytesIO
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import av
from PIL import ImageDraw
import streamlit as st
from core.video_pipeline import analyze
from core.video_tracks import Gate
from core.review import review
from core.video_event_index import query_events, incident_summary

st.set_page_config(page_title="Video analysis",layout="wide")
st.title("Video analysis")
root=Path(__file__).resolve().parents[1]
demo=root/"video_demo"
source=st.radio("Footage",["Warehouse gate · AI-generated","Upload MP4"],horizontal=True)
custom=source=="Upload MP4"
if custom:
    upload=st.file_uploader("Fixed-camera MP4",type=["mp4"])
    if upload is None:
        st.stop()
    if upload.size>64*1024**2:
        st.error("Choose a clip up to 64 MiB.")
        st.stop()
    data=upload.getvalue()
else:
    data=(demo/"car_entering.mp4").read_bytes()
clip_id=sha256(data).hexdigest()[:12]
with st.expander("Configure gate and analysis",expanded=custom):
    st.caption("Coordinates are fractions of image width and height. Mark the two gatepost bases.")
    cols=st.columns(4)
    pts=[c.number_input(label,0.,1.,v,.005,format="%.3f",key=clip_id+label)
         for c,label,v in zip(cols,["Start X","Start Y","End X","End Y"],[.38,.565,.79,.755])]
    sign=st.radio("Interior side of the directed line",[-1,1],
                  format_func=lambda n:"Above a left-to-right line" if n==-1 else "Below a left-to-right line")
    mode=st.selectbox("Boundary policy",["warehouse","perimeter"])
    hz=st.slider("Analyzed frames per second",1,12,6)
    confidence=st.slider("Minimum detection confidence",.10,.90,.30)
    dwell=st.number_input("Stationary threshold (seconds, demo default 300)",1,1800,300)
    proximity=st.slider("Person–vehicle image proximity (normalized units)",.01,.30,.07)
    polygons_text=st.text_area("Optional zone polygons (normalized JSON, first overlap wins)",value="{}")
    direction=st.selectbox("Prohibited direction",["None","entry","exit"])
    sensor_upload=st.file_uploader("Optional telemetry sidecar (JSON)",type=["json"])
    st.caption(f"Sidecar source_video must be {clip_id}. See the README for the schema.")
    watch=st.checkbox("Record after-hours restricted-zone presence (requires a recording start)")
    start=st.text_input("Known recording start (ISO with UTC offset, optional)")
    st.caption("After-hours loitering needs a recording start. Thresholds below 300 s are experimental.")
    try:
        polygons=json.loads(polygons_text)
        sidecar=json.loads(sensor_upload.getvalue()) if sensor_upload else []
        if not isinstance(sidecar,list) or any(not isinstance(row,dict) for row in sidecar):
            raise ValueError("Telemetry must be a JSON array of records.")
        gate=Gate(tuple(pts[:2]),tuple(pts[2:]),sign)
        with av.open(BytesIO(data),format="mov",options={"enable_drefs":"0"}) as container:
            first=next(container.decode(video=0)).to_image()
        first.thumbnail((640,480))
        draw=ImageDraw.Draw(first)
        draw.line([(gate.a[0]*first.width,gate.a[1]*first.height),
                   (gate.b[0]*first.width,gate.b[1]*first.height)],fill="yellow",width=4)
        st.image(first,caption="Configured gate on the first frame")
        instant=datetime.fromisoformat(start) if start.strip() else None
        if instant and instant.utcoffset() is None:
            raise ValueError("Include a UTC offset.")
    except (ValueError,IndexError,StopIteration,av.error.FFmpegError) as exc:
        st.error(f"Check clip or settings: {exc}")
        st.stop()
    key=(clip_id,tuple(pts),sign,mode,hz,confidence,dwell,start,proximity,polygons_text,direction,sha256(json.dumps(sidecar).encode()).hexdigest(),watch)
    if st.button("Analyze footage",type="primary"):
        cache=TemporaryDirectory()
        try:
            with st.spinner("Detecting, tracking and writing evidence"):
                analyze(data,cache.name,gate=gate,mode=mode,hz=hz,confidence=confidence,start=instant,dwell=dwell,proximity=proximity,
                        zones_map=polygons,telemetry=sidecar,presence_watch=watch,forbidden_direction=None if direction=="None" else direction)
        except (ValueError,av.error.FFmpegError,ImportError) as exc:
            cache.cleanup()
            st.error(f"Analysis could not finish: {exc}")
            st.stop()
        st.session_state.video_run=(key,cache)
run=st.session_state.get("video_run")
if run and run[0]==key:
    directory=Path(run[1].name)
elif not custom and key==(clip_id,(.38,.565,.79,.755),-1,"warehouse",6,.30,300,"",.07,"{}","None",sha256(b"[]").hexdigest(),False):
    directory=demo/"verified"
    st.caption("Saved detector run on the bundled clip. Choose Analyze footage to reproduce it.")
else:
    st.info("Run analysis for these settings.")
    st.stop()
r=json.loads((directory/"results.json").read_text())
samples=r["samples"]
lookup={s["frame"]:s for s in samples}
tracks=sorted({o["track"] for s in samples for o in s["objects"]})
event_db=directory/"analysis.sqlite"
all_events=query_events(event_db)
sentence,summary_ids=incident_summary(all_events,len(samples))
st.subheader("Video summary")
st.write(sentence)
if summary_ids:
    st.caption("Source frames · " + ", ".join(summary_ids))
alerts,index_tab,search,history,validation=st.tabs(
    ["Alerts and evidence","Event index","Search frames","Tracks and questions","Validation"])
with index_tab:
    cols=st.columns(3)
    object_name=cols[0].selectbox("Object class",["All","car","truck","person","bus","bicycle","motorcycle","telemetry"])
    track_filter=cols[1].selectbox("Track ID",["All",*sorted({e["track"] for e in all_events})])
    event_filter=cols[2].selectbox("Event type",["All",*sorted({e["event"] for e in all_events})])
    times=st.columns(2)
    start_sec=times[0].number_input("Events from (seconds)",min_value=0.,value=0.)
    end_sec=times[1].number_input("Events through (seconds)",min_value=0.,value=float(samples[-1]["seconds"]))
    values=["" if v=="All" else v for v in [object_name,track_filter,event_filter]]
    if start_sec>end_sec:
        st.warning("Choose an end time at or after the start.")
    else:
        hits=query_events(event_db,start_sec,end_sec,*values)
        if hits:
            st.dataframe([{"Time (s)":e["seconds"],"Object":e["object"],"Track ID":e["track"],
                           "Event":e["event"],"Zone":e["zone"],"Severity":e["severity"]} for e in hits],
                         hide_index=True)
            row=st.selectbox("Inspect event",hits,format_func=lambda e:f"{e['seconds']:.2f} s · {e['description']}")
            for fid in row["evidence"]:
                st.image(str(directory/f"{fid}.jpg"),caption=f"{fid} · {lookup[fid]['seconds']:.2f} s")
        else:
            st.info("No recorded events match these filters.")
with validation:
    proof=json.loads((root/"data/validation.json").read_text())
    st.subheader("Packaged release checks")
    st.write(f"{proof['passed']} automated tests passed on Python {proof['python']}.")
    st.caption("Saved release results. Uploading a clip does not rerun the test suite.")
    st.table(proof["examples"])
    st.write("Simulated experiment: 19 single-frame notifications became one supported dwell alert. "
             "The brief sighting and nine-minute coverage gap each produced zero temporal alerts.")
    st.write("Video experiment: 3, 6 and 12 analyzed frames per second each produced one gate-crossing alert on the supplied generated clip.")
with alerts:
    review_dir=st.session_state.setdefault("operator_review_dir",None)
    if review_dir is None:
        review_dir=TemporaryDirectory()
        st.session_state.operator_review_dir=review_dir
    if not r["decisions"]:
        st.write("No policy decision recorded.")
    for d in r["decisions"]:
        st.subheader(f"{d['severity']} · {d['rule'].replace('_',' ')}")
        st.write(d["reason"],d["recommendation"])
        triage=d.get("triage",{})
        st.caption(f"Illustrative triage points: {triage.get('points',0)} · "
                   + ", ".join(f"{signal} +{points}" for signal,points in triage.get("factors",[])))
        rid=sha256(repr((key,d["rule"],d["subject"],d["frame_id"])).encode()).hexdigest()
        options=["Unreviewed","Confirmed","Dismissed"]
        path=Path(review_dir.name)/"review.sqlite"
        choice=st.selectbox("Operator review (this session)",options,index=options.index(review(path,rid)),key=rid)
        review(path,rid,choice)
        for fid in dict.fromkeys(x.split("/")[0] for x in d["evidence"]):
            s=lookup[fid]
            left,right=st.columns(2)
            left.image(str(directory/f"{fid}.jpg"),caption=f"Source frame {s['number']} · {s['seconds']:.3f} s")
            right.image(str(directory/f"{fid}-overlay.jpg"),caption="Model boxes, track IDs and calibrated gate")
with search:
    query=st.text_input("Class, track ID or frame ID").strip().casefold()
    cols=st.columns(2)
    lo=cols[0].number_input("From (clip seconds)",min_value=0.,value=0.)
    hi=cols[1].number_input("Through (clip seconds)",min_value=0.,value=float(samples[-1]["seconds"]))
    matches=[s for s in samples if lo<=s["seconds"]<=hi and
             (query in s["frame"].lower() or any(query in (o["track"]+" "+o["label"]).lower() for o in s["objects"]))]
    if matches:
        s=st.selectbox("Matching frames",matches,format_func=lambda s:f"{s['number']} · {s['seconds']:.3f} s")
        st.image(str(directory/(s["frame"]+"-overlay.jpg")))
        st.dataframe(s["objects"])
    else:
        st.write("No matching frames.")
with history:
    from core.video_analyst import video_answer
    text=st.text_input("Ask about this video",placeholder="How many vehicles entered? Why was this alert raised?")
    if text:
        reply=video_answer(text,r)
        model=os.environ.get("OLLAMA_MODEL","").strip()
        if model and st.button("Interpret question with local AI"):
            from core.video_analyst import model_question
            try:
                reply=model_question(text,r,model)
            except (ValueError,KeyError,TypeError,OSError):
                st.warning("Local model unavailable. Showing the standard lookup.")
        st.write(reply.text)
        if reply.evidence:
            with st.expander("Answer evidence"):
                st.caption(", ".join(reply.evidence))
                selected=st.selectbox("Inspect cited frame",reply.evidence)
                st.image(str(directory/(selected+"-overlay.jpg")))
    track=st.selectbox("Track",tracks) if tracks else None
    if track:
        observations=[(s,o) for s in samples for o in s["objects"] if o["track"]==track]
        st.write(f"{track} · first seen {observations[0][0]['seconds']:.3f} s · last seen "
                 f"{observations[-1][0]['seconds']:.3f} s · {len(observations)} observations")
        question=st.selectbox("Ask about this track",["When did it cross?","Where was it last seen?",
                                                     "Was it near a person or vehicle?","Show trajectory"])
        if question.startswith("When"):
            hits=[(s,o) for s,o in observations if o["before"]]
            for s,o in hits:
                st.write(f"{o['action']} at {s['seconds']:.3f} s · {o['before']} → {s['frame']}")
            if not hits:
                st.write("No supported crossing.")
        elif question.startswith("Where"):
            s,o=observations[-1]
            st.write(f"{o['zone']} · {s['seconds']:.3f} s · {s['frame']}")
        elif question.startswith("Was"):
            hits=[(s["frame"],p) for s in samples for p in s["near"] if track in p]
            st.write(hits or "No configured image-plane proximity observation.")
        else:
            st.dataframe([dict(seconds=s["seconds"],frame=s["number"],x=o["point"][0],y=o["point"][1],
                               action=o["action"]) for s,o in observations])
st.download_button("Download analysis JSON",(directory/"results.json").read_bytes(),"video-analysis.json")

st.video(str(directory/"annotated.mp4"))
st.download_button("Download annotated MP4",(directory/"annotated.mp4").read_bytes(),"annotated-patrol.mp4","video/mp4")
