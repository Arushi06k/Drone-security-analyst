import av
import streamlit as st
from core.video_intake import sample_video

st.set_page_config(page_title="MP4 preview", layout="wide")
st.title("MP4 evidence preview")
st.write("Inspect a timestamped sample from each available second in the first 90 seconds of footage.")
clip = st.file_uploader("Choose an MP4 clip (up to 64 MiB)", type=["mp4"])
if clip and st.button("Extract preview frames"):
    try:
        with st.spinner("Decoding video frames"):
            samples = sample_video(clip.getbuffer())
    except (ValueError, av.error.FFmpegError) as exc:
        st.error(f"Could not preview this clip. {exc}")
    else:
        st.write(f"{len(samples)} timestamped samples from {clip.name}")
        st.caption("Times are elapsed from the first decoded frame. This preview performs frame extraction only.")
        columns = st.columns(3)
        for i, sample in enumerate(samples):
            columns[i % 3].image(sample.jpeg, caption=f"Frame {sample.frame_number} · {sample.seconds:.3f} s")
