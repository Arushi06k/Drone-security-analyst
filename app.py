from datetime import time
import os

from core.analyst import answer, model_summary, summary, summary_facts

import streamlit as st

from dashboard_data import clock, search, snapshot
from simulator.generator import generate_frames

st.set_page_config(page_title="Warehouse patrol", page_icon="📍", layout="wide")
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


st.title("Warehouse patrol")
st.caption("Simulated drone observations · 7 December 2026 · Property time (IST)")
position = st.session_state.position
left, middle, right = st.columns(3)
left.button("Restart replay", on_click=move, args=(0,), disabled=position == 0)
middle.button("Next frame", on_click=move, args=(min(total, position + 1),), disabled=position == total)
right.button("Show full patrol", on_click=move, args=(total,), disabled=position == total)
indexed, events, decisions = snapshot(frames[:position])
by_id = {frame["frame_id"]: frame for frame in indexed}
counts = st.columns(3)
counts[0].metric("Frames processed", f"{position} / {total}")
counts[1].metric("Alerts", sum(d["disposition"] == "alert" for d in decisions))
counts[2].metric("Guard exemptions", sum(d["disposition"] == "suppressed" for d in decisions))
if indexed:
    with st.expander("Latest frame", expanded=position < total):
        show_frame(indexed[-1])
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
decisions_tab, search_tab, analyst_tab = st.tabs(["Decisions and evidence", "Frame and event search", "Ask the analyst"])
with decisions_tab:
    if not decisions:
        st.info("No alert or exemption has been recorded at this point in the patrol.")
    for d in decisions:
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
