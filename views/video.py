"""Clean video-analysis dashboard; advanced evaluator tools remain available."""
from datetime import datetime
from io import BytesIO
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import av
from base64 import b64encode

import streamlit as st

from ui_common import edit_gate, design, card, picture, NAMES
from core.video_intake import sample_video
from core.video_pipeline import analyze
from core.video_tracks import Gate
from core.review import review
from core.video_event_index import query_events, incident_summary


design()
st.title("Video Analysis")
st.caption("Analyze a fixed-camera warehouse video, review policy alerts, and inspect visual evidence.")

root = Path(__file__).resolve().parents[1]
demo = root / "video_demo"

# 1. Select source footage
source = st.radio(
    "Choose footage",
    ["Provided demo video", "Upload an MP4"],
    horizontal=True,
)
custom = source == "Upload an MP4"

if custom:
    upload = st.file_uploader("Upload fixed-camera footage (MP4, up to 64 MiB)", type=["mp4"])
    if upload is None:
        st.info("Upload an MP4 to continue.")
        st.stop()
    if upload.size > 64 * 1024**2:
        st.error("Choose a clip up to 64 MiB.")
        st.stop()
    data = upload.getvalue()
    filename = upload.name
else:
    demo_video = demo / "car_entering.mp4"
    if not demo_video.exists():
        st.error("The bundled demo video could not be found.")
        st.stop()
    data = demo_video.read_bytes()
    filename = demo_video.name

clip_id = sha256(data).hexdigest()[:12]

# 2. Decode a small preview and retain it across Streamlit reruns
try:
    if st.session_state.get("preview_id") != clip_id:
        preview_frames = sample_video(data)
        with av.open(BytesIO(data), format="mov", options={"enable_drefs": "0"}) as container:
            stream = container.streams.video[0]
            duration = (
                float(stream.duration * stream.time_base)
                if stream.duration is not None else None
            )
            metadata = (stream.width, stream.height, duration)
        st.session_state.preview = (preview_frames, metadata)
        st.session_state.preview_id = clip_id

    frames, (width, height, duration) = st.session_state.preview
except (ValueError, OSError, av.error.FFmpegError) as exc:
    st.error(f"Unable to preview this MP4: {exc}")
    st.stop()

with st.expander("Preview video", expanded=custom):
    length = f"{duration:.2f} seconds" if duration is not None else "Duration unavailable"
    st.caption(f"{filename} · {width} × {height} · {length}")
    st.video(data)
    st.caption("Optional: inspect one of the sampled frames.")
    selected = st.selectbox(
        "Sampled frame",
        frames,
        format_func=lambda f: f"Frame {f.frame_number} · {f.seconds:.2f} s",
        key="preview_" + clip_id,
    )
    st.image(selected.jpeg, caption=f"Source frame {selected.frame_number}", width=480)


# 3. Internal analysis configuration
# Configuration controls are intentionally hidden from the dashboard.
# The existing analysis pipeline continues to use these defaults.

defaults = [.38, .565, .79, .755]
points = defaults
sign = -1

mode = "warehouse"
hz = 6
confidence = .30
dwell = 300
proximity = .07

polygons = {}
polygons_text = "{}"
sidecar = []
direction = "None"
watch = False
start = ""
instant = None

gate = Gate(tuple(points[:2]), tuple(points[2:]), sign)

analysis_key = (
    clip_id, tuple(points), sign, mode, hz, confidence, dwell, start,
    proximity, polygons_text, direction,
    sha256(json.dumps(sidecar).encode()).hexdigest(), watch,
)
# 5. Run analysis
if st.button("Analyze footage", type="primary", use_container_width=True):
    cache = TemporaryDirectory()
    try:
        with st.status("Analyzing video…", expanded=True) as progress:
            analyze(
                data,
                cache.name,
                gate=gate,
                mode=mode,
                hz=hz,
                confidence=confidence,
                start=instant,
                dwell=dwell,
                proximity=proximity,
                on_progress=lambda stage: progress.update(label=stage),
                zones_map=polygons,
                telemetry=sidecar,
                presence_watch=watch,
                forbidden_direction=None if direction == "None" else direction,
            )
            progress.update(label="Analysis complete", state="complete")

        # Keep the TemporaryDirectory object alive in session state for evidence access.
        previous_run = st.session_state.get("video_run")
        st.session_state.video_run = (analysis_key, cache)

        # Clean up the previous run only after the new run has completed successfully.
        if previous_run and previous_run[1] is not cache:
            try:
                previous_run[1].cleanup()
            except (OSError, PermissionError):
                pass
    except (ValueError, OSError, RuntimeError, av.error.FFmpegError, ImportError) as exc:
        cache.cleanup()
        st.error(f"Analysis could not finish: {exc}")
        st.stop()

# 6. Load current result
run = st.session_state.get("video_run")
if run and run[0] == analysis_key:
    directory = Path(run[1].name)
elif (
    not custom
    and analysis_key == (
        clip_id, (.38, .565, .79, .755), -1, "warehouse", 6, .30, 300, "",
        .07, "{}", "None", sha256(b"[]").hexdigest(), False,
    )
):
    directory = demo / "verified"
    st.caption("Showing the saved analysis for the bundled demo. Run analysis to reproduce it.")
else:
    st.info("Choose your gate settings, then select **Analyze footage** to generate the report.")
    st.stop()

try:
    report = json.loads((directory / "results.json").read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError) as exc:
    st.error(f"The analysis report could not be loaded: {exc}")
    st.stop()

samples = report["samples"]
lookup = {sample["frame"]: sample for sample in samples}
tracks = sorted({obj["track"] for sample in samples for obj in sample["objects"]})
event_db = directory / "analysis.sqlite"
all_events = query_events(event_db)
summary, summary_ids = incident_summary(all_events, len(samples))
decisions = report["decisions"]
active_alerts = [item for item in decisions if item["disposition"] == "alert"]

severity_rank = {"CRITICAL": 0, "HIGH": 1, "WARNING": 2}
lead = min(
    active_alerts,
    key=lambda item: severity_rank.get(item["severity"], 3),
    default=None,
)
overall_status = (
    "Critical incident"
    if lead and lead["severity"] == "CRITICAL"
    else "Review required"
    if lead
    else "No policy alert recorded"
)

# 7. Main report: only the information most users need
st.divider()
st.subheader("Analysis report")
if lead:
    card(
        lead["severity"],
        overall_status,
        "Recommended action",
        lead["recommendation"],
    )
else:
    card(
        "OBSERVED",
        overall_status,
        "Analysis completed",
        "No policy alert was recorded. Review the observations and evidence before drawing a conclusion.",
    )

st.markdown("**Video summary**")
st.write(summary)
if summary_ids:
    st.caption("Supporting frames: " + ", ".join(summary_ids))

people = {
    obj["track"]
    for sample in samples for obj in sample["objects"]
    if obj["label"] == "person"
}
vehicles = {
    obj["track"]
    for sample in samples for obj in sample["objects"]
    if obj["label"] != "person"
}
metrics = [
    ("People tracked", len(people)),
    ("Vehicles tracked", len(vehicles)),
    ("Gate crossings", sum(event["kind"] in ("entry", "exit") for event in report["events"])),
    ("Policy alerts", len(active_alerts)),
]
columns = st.columns(4)
for column, (label, value) in zip(columns, metrics):
    column.metric(label, value)

# Alerts and evidence are the primary detail section.
st.subheader("Alerts and evidence")
if not decisions:
    st.info("No policy decision was recorded for this video.")
else:
    for item in decisions:
        frame_id, zone = item["frame_id"].split("/", 1)
        sample = lookup.get(frame_id)
        timestamp = f"{sample['seconds']:.2f} s" if sample else "Time unavailable"
        subject = item["subject"].removeprefix(report["source"] + "-")
        card(
            item["severity"],
            NAMES.get(item["rule"], item["rule"].replace("_", " ").title()),
            f"{timestamp} · {subject} · {zone}",
            item["recommendation"],
        )
        st.write(item["reason"])
        evidence_ids = list(dict.fromkeys(frame.split("/")[0] for frame in item["evidence"]))
        for frame_id in evidence_ids:
            sample = lookup.get(frame_id)
            if not sample:
                continue
            st.caption(f"Evidence · Frame {sample['number']} · {sample['seconds']:.3f} seconds")
            source_col, overlay_col = st.columns(2)
            source_path = directory / f"{frame_id}.jpg"
            overlay_path = directory / f"{frame_id}-overlay.jpg"
            if source_path.exists():
                picture(source_col, source_path, caption="Original frame")
            if overlay_path.exists():
                picture(overlay_col, overlay_path, caption="Detection and tracking overlay")

# Annotated output remains easy to find, but does not dominate the report.
annotated_path = directory / "annotated.mp4"
if annotated_path.exists():
    with st.expander("View annotated video", expanded=False):
        annotated = annotated_path.read_bytes()
        st.video(annotated)
        st.download_button(
            "Download annotated video",
            annotated,
            "annotated-patrol.mp4",
            "video/mp4",
        )

# 8. Keep specialist tools available without crowding the main dashboard.
with st.expander("Advanced tools", expanded=False):
    event_tab, search_tab, analyst_tab, review_tab, validation_tab = st.tabs(
        ["Event index", "Search frames", "Analyst Q&A", "Operator review", "Validation"]
    )

    with event_tab:
        st.caption("Filter the indexed observations and policy events.")
        columns = st.columns(3)
        object_filter = columns[0].selectbox(
            "Object class",
            ["All", "car", "truck", "person", "bus", "bicycle", "motorcycle", "telemetry"],
        )
        track_filter = columns[1].selectbox(
            "Track ID",
            ["All", *sorted({event["track"] for event in all_events})],
        )
        event_filter = columns[2].selectbox(
            "Event type",
            ["All", *sorted({event["event"] for event in all_events})],
        )
        time_cols = st.columns(2)
        from_seconds = time_cols[0].number_input("From (seconds)", min_value=0.0, value=0.0)
        to_seconds = time_cols[1].number_input(
            "Through (seconds)",
            min_value=0.0,
            value=float(samples[-1]["seconds"]),
        )
        if from_seconds > to_seconds:
            st.warning("The end time must be after the start time.")
        else:
            hits = query_events(
                event_db,
                from_seconds,
                to_seconds,
                "" if object_filter == "All" else object_filter,
                "" if track_filter == "All" else track_filter,
                "" if event_filter == "All" else event_filter,
            )
            if hits:
                st.dataframe(
                    [
                        {
                            "Time (s)": event["seconds"],
                            "Object": event["object"],
                            "Track ID": event["track"],
                            "Event": event["event"],
                            "Zone": event["zone"],
                            "Severity": event["severity"],
                        }
                        for event in hits
                    ],
                    hide_index=True,
                )
            else:
                st.info("No events match these filters.")

    with search_tab:
        query = st.text_input("Search by class, track ID, or frame ID").strip().casefold()
        time_cols = st.columns(2)
        lower = time_cols[0].number_input("Search from (seconds)", min_value=0.0, value=0.0)
        upper = time_cols[1].number_input(
            "Search through (seconds)",
            min_value=0.0,
            value=float(samples[-1]["seconds"]),
        )
        matches = [
            sample for sample in samples
            if lower <= sample["seconds"] <= upper
            and (
                query in sample["frame"].lower()
                or any(
                    query in (obj["track"] + " " + obj["label"]).lower()
                    for obj in sample["objects"]
                )
            )
        ]
        if matches:
            selected = st.selectbox(
                "Matching frame",
                matches,
                format_func=lambda sample: f"{sample['number']} · {sample['seconds']:.3f} s",
            )
            overlay = directory / (selected["frame"] + "-overlay.jpg")
            if overlay.exists():
                picture(st, overlay, "Annotated search result")
            st.dataframe(selected["objects"])
        else:
            st.info("No matching frames.")

    with analyst_tab:
        from core.video_analyst import video_answer

        question_text = st.text_input(
            "Ask about this video",
            placeholder="How many vehicles entered? Why was this alert raised?",
        )
        if question_text:
            reply = video_answer(question_text, report)
            model_name = os.environ.get("OLLAMA_MODEL", "").strip()
            if model_name and st.button("Interpret with local AI"):
                from core.video_analyst import model_question
                try:
                    reply = model_question(question_text, report, model_name)
                except (ValueError, KeyError, TypeError, OSError):
                    st.warning("Local model unavailable. Showing the standard evidence-based lookup.")
            st.write(reply.text)
            if reply.evidence:
                st.caption("Answer evidence: " + ", ".join(reply.evidence))
                selected_evidence = st.selectbox("Inspect cited frame", reply.evidence)
                evidence_path = directory / (selected_evidence + "-overlay.jpg")
                if evidence_path.exists():
                    picture(st, evidence_path, "Cited evidence frame")

        if tracks:
            selected_track = st.selectbox("Inspect track", tracks)
            observations = [
                (sample, obj)
                for sample in samples
                for obj in sample["objects"]
                if obj["track"] == selected_track
            ]
            st.write(
                f"{selected_track} · first seen {observations[0][0]['seconds']:.3f} s · "
                f"last seen {observations[-1][0]['seconds']:.3f} s · "
                f"{len(observations)} observations"
            )
            track_question = st.selectbox(
                "Track question",
                ["When did it cross?", "Where was it last seen?", "Was it near another object?", "Show trajectory"],
            )
            if track_question.startswith("When"):
                crossings = [(sample, obj) for sample, obj in observations if obj["before"]]
                if crossings:
                    for sample, obj in crossings:
                        st.write(
                            f"{obj['action']} at {sample['seconds']:.3f} s · "
                            f"{obj['before']} → {sample['frame']}"
                        )
                else:
                    st.write("No supported crossing.")
            elif track_question.startswith("Where"):
                sample, obj = observations[-1]
                st.write(f"{obj['zone']} · {sample['seconds']:.3f} s · {sample['frame']}")
            elif track_question.startswith("Was"):
                nearby = [
                    (sample["frame"], pair)
                    for sample in samples
                    for pair in sample["near"]
                    if selected_track in pair
                ]
                st.write(nearby or "No configured image-plane proximity observation.")
            else:
                st.dataframe(
                    [
                        {
                            "Seconds": sample["seconds"],
                            "Frame": sample["number"],
                            "X": obj["point"][0],
                            "Y": obj["point"][1],
                            "Action": obj["action"],
                        }
                        for sample, obj in observations
                    ]
                )

    with review_tab:
        st.caption("Operator disposition is recorded separately from the underlying policy decision.")
        review_dir = st.session_state.get("operator_review_dir")
        if review_dir is None:
            review_dir = TemporaryDirectory()
            st.session_state.operator_review_dir = review_dir

        if not decisions:
            st.info("There are no policy decisions to review.")
        for item in decisions:
            frame_id, zone = item["frame_id"].split("/", 1)
            review_id = sha256(
                repr((analysis_key, item["rule"], item["subject"], item["frame_id"])).encode()
            ).hexdigest()
            options = ["Unreviewed", "Confirmed", "Dismissed"]
            current = review(Path(review_dir.name) / "review.sqlite", review_id)
            choice = st.selectbox(
                f"{item['rule'].replace('_', ' ').title()} · {item['subject']} · {zone}",
                options,
                index=options.index(current),
                key=review_id,
            )
            review(Path(review_dir.name) / "review.sqlite", review_id, choice)

    with validation_tab:
        proof_path = root / "data" / "validation.json"
        if proof_path.exists():
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            st.write(f"Packaged release checks: {proof['passed']} tests passed on Python {proof['python']}.")
            st.table(proof["examples"])
        else:
            st.info("No packaged validation summary is available.")

# Downloadable machine-readable report is available at the bottom, not in the primary workflow.
with st.expander("Export analysis data", expanded=False):
    results_path = directory / "results.json"
    if results_path.exists():
        st.download_button(
            "Download analysis JSON",
            results_path.read_bytes(),
            "video-analysis.json",
            "application/json",
        )
