from datetime import time
import os

from core.analyst import answer, model_summary, summary, summary_facts

import streamlit as st

from dashboard_data import clock, search, snapshot
from simulator.generator import generate_frames

from ui_common import design,card,COLORS,NAMES
import time as timer
design()
frames = generate_frames()
total = len(frames)
st.session_state.setdefault("position", total)


def move(position):
    st.session_state.position = position
    st.session_state.pop("conversation", None)
    st.session_state.pop("briefing", None)


def show_frame(frame):
    st.markdown(f"**{frame['frame_id']} · {clock(frame['timestamp'])} IST · {frame['telemetry']['location']}**")
    st.write(frame["caption"])
    telemetry = frame["telemetry"]
    st.caption(f"{telemetry['drone_id']} · Battery {telemetry['battery']}% · "
               f"Altitude {telemetry['altitude']} m · East {telemetry['east_m']} m / North {telemetry['north_m']} m")
    for obj in frame["objects"]:
        attrs = obj["attributes"]
        details = ", ".join(f"{key}={value}" for key, value in attrs.items())
        st.text(f"{obj['track_id']} · {obj['action']} · {details}")


@st.cache_data(show_spinner=False)
def stored_patrol():
    return snapshot(generate_frames())

def manual(n):
    st.session_state.playing=False
    move(n)

def play(n):
    move(n)
    st.session_state.playing=True
    st.session_state.next_tick=timer.monotonic()+1.15

position=st.session_state.position
playing=st.session_state.get("playing",False)
@st.fragment(run_every=1.2 if playing else None)
def advance():
    if st.session_state.get("playing") and timer.monotonic()>=st.session_state.next_tick:
        n=min(total,st.session_state.position+1)
        move(n)
        st.session_state.next_tick=timer.monotonic()+1.15
        st.session_state.playing=n<total
        st.rerun()
advance()
all_frames,all_events,all_decisions=stored_patrol()
indexed=all_frames[:position]
by_id={f["frame_id"]:f for f in indexed}
events=[e for e in all_events if e["frame_id"] in by_id]
decisions=[d for d in all_decisions if d["frame_id"] in by_id]
st.title("Warehouse security overview")
st.caption("Simulated warehouse patrol · 7 December 2026 · IST")
counts=st.columns(4)
counts[0].metric("Patrol completed" if position==total else "Patrol in progress",f"{position} / {total}")
counts[1].metric("Security alerts",sum(d["severity"] in ("HIGH","CRITICAL") for d in decisions))
counts[2].metric("Safety warnings",sum(d["severity"]=="WARNING" for d in decisions))
counts[3].metric("Guard exemptions",sum(d["disposition"]=="suppressed" for d in decisions))
facts = summary_facts(indexed, decisions)
briefing = st.session_state.get("briefing", summary(indexed, facts))
st.subheader("Patrol summary")
st.write(briefing.text)
if briefing.evidence:
    st.caption("Evidence · " + ", ".join(briefing.evidence))
model = os.environ.get("OLLAMA_MODEL", "").strip()
if model and len(facts) > 1:
    if st.button("Prioritize summary with local AI"):
        try:
            st.session_state.briefing = model_summary(indexed, facts, model)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            st.warning("Local model unavailable or invalid response. Showing the evidence summary.")
        else:
            st.rerun()
if "briefing" in st.session_state:
    st.caption("Local AI selected the lead incident from verified facts.")
st.subheader("Patrol playback")
controls=st.columns(5)
controls[0].button("Show full patrol",on_click=play,args=(1,),type="primary")
if playing:
    controls[1].button("Pause",on_click=manual,args=(position,))
else:
    controls[1].button("Resume",on_click=play,args=(position,),disabled=position==total)
controls[2].button("Restart",on_click=manual,args=(1,))
controls[3].button("Previous",on_click=manual,args=(max(1,position-1),),disabled=position<=1)
controls[4].button("Next frame",on_click=manual,args=(min(total,position+1),),disabled=position==total)
ticks=[]
for number,f in enumerate(all_frames,1):
    ds=[d for d in decisions if d["frame_id"]==f["frame_id"]]
    sev=next((v for v in ("CRITICAL","HIGH","WARNING","INFO") if any(d["severity"]==v for d in ds)), "OBSERVED")
    name=sev if ds else ("No new decision" if number<=position else "Upcoming")
    color=COLORS[sev] if number<=position else "#334254"
    if any(d["disposition"]=="suppressed" for d in ds):
        color=f"linear-gradient(90deg,{color} 55%,{COLORS['EXEMPT']} 55%)"
        name+=" · verified exemption"
    ticks.append(f'<span class="tick {"current" if number==position else ""}" style="background:{color}" title="Frame {number}: {name}"></span>')
st.markdown('<div class="timeline">'+"".join(ticks)+'</div>',unsafe_allow_html=True)
st.caption("Grey · observation   /   Red · security alert   /   Amber · warning   /   Blue · exemption")
current=indexed[-1]
now=[d for d in decisions if d["frame_id"]==current["frame_id"]]
st.write(f"**Frame {position} · {clock(current['timestamp'])} IST · {current['telemetry']['location']}**",current["caption"])
st.caption(" · ".join(d["severity"] for d in now) or "Observation recorded · no new policy decision")
with st.expander("Current observation and telemetry"):
    show_frame(current)
decisions_tab, search_tab, analyst_tab = st.tabs(["Decisions and evidence", "Frame and event search", "Ask the analyst"])
with decisions_tab:
    if not decisions:
        st.info("No alert or exemption has been recorded at this point in the patrol.")
    for d in decisions:
        status="EXEMPT" if d["disposition"]=="suppressed" else d["severity"]
        card(status,"Verified on-duty guard" if status=="EXEMPT" else NAMES.get(d["rule"],d["rule"]),
             f"{clock(d['timestamp'])} IST · {d['subject']} · {by_id[d['frame_id']]['telemetry']['location']}",d["recommendation"])
        with st.expander(f"{d['severity']} · {d['subject']} · {d['rule'].replace('_', ' ')} · {clock(d['timestamp'])}"):
            st.write(d["reason"])
            st.write(d["recommendation"])
            st.caption(f"Illustrative triage points: {d['triage']['points']} · "
                       + ", ".join(f"{s} +{v}" for s,v in d["triage"]["factors"]))
            for fid in d["evidence"]:
                show_frame(by_id[fid])
with search_tab:
    query = st.text_input("Frame ID, object, zone or caption", placeholder="Try VEH-001 or F011")
    cols = st.columns(2)
    start = cols[0].time_input("From (IST)", time(0))
    end = cols[1].time_input("Through (IST)", time(23, 59, 59))
    if start > end:
        st.warning("Choose an end time at or after the start time.")
    else:
        matches = search(indexed, query, start, end)
        st.caption(f"{len(matches)} matching frames")
        for f in matches:
            fid = f["frame_id"]
            with st.expander(f"{fid} · {clock(f['timestamp'])} · {f['caption']}"):
                show_frame(f)
                for event in events:
                    if event["frame_id"] == fid:
                        st.write(f"{event['track_id']} · {event['kind']} · "
                                 f"{event['entries']} entries / {event['exits']} exits")
                for decision in decisions:
                    if decision["frame_id"] == fid:
                        st.write(f"{decision['severity']} · {decision['subject']} · {decision['reason']}")

with analyst_tab:
    st.caption("Ask about the processed replay. Try “What objects were in the video?”, "
               "“How many times did the truck enter?” or “Why was the guard exempted?”")
    history = st.session_state.setdefault("conversation", [])
    with st.form("ask", clear_on_submit=True):
        question = st.text_input("Your question", max_chars=240)
        submitted = st.form_submit_button("Ask")
    if submitted and question.strip():
        previous_subject = history[-1][1].subject if history else ""
        result = answer(question, indexed, events, decisions, previous_subject)
        history.append((question, result))
        del history[:-8]
    for i, (question, result) in enumerate(reversed(history)):
        st.write(question)
        st.info(result.text)
        if result.evidence:
            with st.expander("Source frames · " + ", ".join(result.evidence) + f" · reply {len(history)-i}"):
                for fid in result.evidence:
                    show_frame(by_id[fid])
