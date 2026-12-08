# Drone Security Analyst

Two input modes feed a shared SQLite context engine and alert policies. Run the bundled 26-frame simulated warehouse patrol or analyze a fixed-camera MP4 with YOLOX-Tiny and ByteTrack. The supplied AI-generated SUV clip, weights, precomputed demo, source images and sampled annotated video are included. The full report is in docs/.

## Run on Windows

Use Python 3.11 or 3.12. The final package was tested on Linux with Python 3.12.16. From the extracted folder containing app.py:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The first installation requires internet access for Python packages. The shipped model runs on CPU locally. Open **Video analysis** in the sidebar. The default view shows the **saved run**. Select **Analyze footage** to reproduce it. In **Alerts and evidence**, inspect frames 157 and 169. In **Tracks and questions**, ask “How many vehicles entered?” or “Why was this alert raised?”. Download the annotated MP4 or JSON from the page. Confirming or dismissing an alert records a separate session-scoped review. The original decision remains auditable.

For simulated replay, use Show full patrol for timed playback, or Restart and Next frame or search VEH-001. Inspect F011 for both the guard suppression and the HIGH alert. Video Analysis includes the source player, sampled frames, draggable gate endpoints and keyboard coordinate entry. Open Advanced settings for the detector and policy controls.

## Reproduce the checks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m experiments
.\.venv\Scripts\python.exe -m video_validation
.\.venv\Scripts\python.exe -m analyze_video video_demo/car_entering.mp4 --output runs/warehouse-01
```

Use a fresh output directory per analysis. The CLI retains the database, raw JPEG source samples, overlays, annotated MP4 and results.json. It accepts --gate AX AY BX BY, --inside-sign, --confidence, --hz, --mode warehouse/perimeter, --start with explicit UTC offset, and --dwell. The dashboard also accepts polygons, proximity, prohibited direction and an optional telemetry file. See `python -m analyze_video --help`.

## Interpret settings

Gate endpoints are normalized pixel coordinates. Mark physical gatepost bases on the displayed image. The side sign defines inward travel. Crossing requires opposite stable sides of the finite segment, with evidence on both sides. Bottom-centre is the tracked ground-contact approximation. Warehouse or perimeter policy selects the boundary meaning. The implicit gate strip covers the finite span and normalized perpendicular distance up to 0.20. Explicit polygons can define Z01–Z05. Example: `{"Z02":[[0.05,0.6],[0.3,0.6],[0.3,0.9],[0.05,0.9]]}`. Polygon coordinates are scene-specific. Labels refer to operator-configured policy zones.

The default dwell threshold is 300 s. A shorter value is an explicitly experimental configuration. After-hours loitering requires a trusted start time. The internal epoch for unknown wall time is solely an ordering coordinate; the video UI displays clip seconds. The supplied demo has no telemetry. A JSON telemetry sidecar is an array of records aligned to this specific clip, for example `[{"source_video":"ed83f1867822","seconds":7.0,"zone":"Z03","drone_id":"D01","battery":65,"airborne":true}]`. This example is synthetic. Only past readings within one second and the same clip and zone qualify. Local image proximity uses normalized ground-contact points, with no physical-distance or intent inference.

Optional local AI: run an Ollama server on the machine hosting Streamlit and set OLLAMA_MODEL to an installed model tag before launching the app. The model may order verified summary facts or select a supported evidence query. Standard mode works without a model. A live Ollama server was not used for final verification.

## Deployment checklist

Place the extracted project contents in a repository you control, including models/ and video_demo/. On a Python-capable Streamlit host, select app.py, Python 3.11 or 3.12 and requirements.txt. The base simulator and stored clip replay can operate without loading the detector. The packages.txt file lists Debian runtime libraries for OpenCV imported by supervision. Start with the bundled reviewed run, then test Analyze footage under the host's memory and time limits. Open the public URL signed out and test both paths. No public deployment URL is included in this package.

For the hiring walkthrough, budget about one minute for the task and inputs, two for the SUV evidence and analyst, one for simulated guard/dwell rules, one for measured experiments, and one for your engineering process and limitations. Share the deployed app, final report and own-voice recording as three separate accessible links.

## Evaluator walkthrough (six minutes)

- **0:00–1:00** Open Video analysis, read the one-sentence summary and select Analyze footage. Explain that the input is an AI-generated clip.
- **1:00–2:30** In Event index choose car, T002, Restricted entry and 6–8 seconds. Inspect source frames at 6.50 and 7.00 seconds. Show the gate boundary in Alerts and evidence.
- **2:30–3:30** Ask how many vehicles entered. Explain how a crossing differs from a sighting.
- **3:30–4:30** Open F011 in the simulated patrol. Explain why identical dwell produced an alert and a guard exemption.
- **4:30–5:00** Open Validation. Identify the pixel-inference test and the synthetic gap test.
- **5:00–6:00** Show the initial prompt and terminal results. Explain one decision you made, one limitation and how you used AI.

## First public launch

1. Add the extracted project contents to a GitHub repository you control. Include the bundled ONNX, MP4 and SQLite evidence database.
2. Sign into share.streamlit.io and create an app from that repository and branch.
3. Choose app.py as the entry point (include the outer folder if present). Select Python 3.12 under Advanced settings. Keep requirements.txt and packages.txt in the project. The default demonstration uses no secrets.
4. Deploy and verify public visibility in a signed-out browser. Open the saved clip, run Analyze footage, find the restricted entry and open both evidence frames. Use the verified public URL in the assignment portal.

Deployment reference: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
