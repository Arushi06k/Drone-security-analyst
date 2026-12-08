---
title: "Drone Security Analyst"
subtitle: "Warehouse patrol, video evidence and controlled evaluation"
date: "8 December 2026"
---

## One vehicle crossing, explained

The supplied 10-second AI-generated warehouse clip produced one restricted-entry alert. A grey SUV approached the open metal gate from outside. The system tracked its ground-contact proxy across the configured threshold and linked the decision to two source frames. The property owner can inspect both images, the proposed direction, the temporary track ID and the rule that fired.

![The yellow overlay joins the gatepost bases. The red dot marks the bottom-centre of the model box. The diagonal painted marking on the driveway is a separate feature.](figures/gate-evidence.jpg)

**Decision.** Track T002 moved from a stable outside observation at 6.50 s to a stable inside observation at 7.00 s. The hard restricted-entry rule raised CRITICAL at frame 169. The interval expresses sampling uncertainty. It does not establish an exact crossing instant, real-world identity or intent. Triage assigned 40 illustrative points for restricted entry. The clip supplied no wall clock, battery readings or authorization records.

**Feature specification.** The owner needs to (1) distinguish sightings from entries and remember occupancy across frames, (2) receive explainable security and safety decisions, and (3) retrieve the source observations behind a decision. The app supports a repeatable simulated drone patrol and uploaded fixed-camera footage. The public-facing demonstration can start from the bundled, saved detector run and reproduce it on demand.

## Simulated patrol outcomes

| Property time | Finding | Evidence |
|---|---|---|
| 00:06 | Unknown person reached 300 stationary seconds; HIGH. The on-duty guard with the same dwell had an audited exemption. | F001 and F011 |
| 09:15 / 12:00 | Blue Ford F150 made two observed entries. A 09:25 exit separates the visits. | F020, F022 and F023 |
| 12:05 | White van crossed into the restricted warehouse; CRITICAL. | F025 |
| 16:30 | Drone battery reached 15%; WARNING with operator return-to-dock review. | F026 |

---

## How the agent reaches a decision

| Module | Input, responsibility and output |
|---|---|
| Simulator and generator | Five planted warehouse scenarios produce 26 timestamped captions, track IDs and simulated drone telemetry. |
| Video perception | PyAV decodes original frames and preserves presentation time. YOLOX-Tiny returns COCO class, confidence and pixel box. ByteTrack associates observations within a clip. Six classes are enabled: person, bicycle, car, motorcycle, bus and truck. |
| Spatial adapter | Operator-defined finite gate and normalized polygons assign spatial context. Opposite stable sides and intersection with the finite segment support a crossing. The adapter emits zone-specific observations with one shared source-frame ID. |
| Context and policy | The shared SQLite engine updates sightings, zone changes, dwell and visit counts in frame order. Rules evaluate entries, overnight gate loitering, guard verification and telemetry. Additional configured conditions cover perimeter entry, wrong-way travel, restricted parking and after-hours presence. |
| Evidence and operator review | Frame and object indexes, source JPEGs, overlays, event rows and decisions support retrieval. Operator confirmation or dismissal is recorded separately in the browser session’s review database. |
| Analyst | Bounded lookups answer questions about objects, crossings, dwell, time and decisions. Optional local Ollama selects a supported query or a verified lead fact. Rule execution and evidence remain deterministic. |

## From pixels to history

**Geometry.** A fixed camera permits a gate line in normalized image coordinates. For the supplied footage, its endpoints are (0.380, 0.565) and (0.790, 0.755). The inward side uses the negative signed distance. A 0.009 deadband reduces side changes from box jitter. A sign change beyond a gatepost cannot trigger a finite-gate crossing. First sighting inside provides occupancy only. The rule rearms on exit or observed departure from the region. Configured polygons take priority for area membership, with the first polygon winning overlaps. Their calibration must be checked for each camera.

**Identity and time.** ByteTrack starts fresh per clip and uses separate association pools for people and vehicles. Track IDs are namespaced by the video content hash. Missing observations interrupt evidence for a crossing. The SQLite adapter supplies one view per monitored zone per analyzed timestamp, including empty views. This prevents a vehicle on one side from making every object in the camera frame appear to share that zone.

**Motion and interactions.** Stationarity uses displacement from an anchored image point, with a 0.016 normalized-radius tolerance. The fixed anchor accumulates slow movement. For the video path the context gap limit is 1.5 sampling intervals. An in-zone stationary vehicle can raise a reviewable warning after the configured dwell time. Image-plane proximity records a pair of tracks and the frame where it occurred. The system cannot translate normalized distance into metres from this camera alone.

**Telemetry and priority.** Optional JSON sidecar readings are stored separately in SQLite and correlated by clip, operator-provided zone and elapsed time. A matching record must be at most one second old and cannot come from the future. When recording start is unknown, the database uses a marked relative-time origin and disables night rules. Default loitering requires 300 supported seconds in the property-local 22:00–06:00 window. A current simulated identity check can exempt an on-duty guard. Battery at or below 15% produces an operator warning and rearms at 20%. The camera supplies none of those telemetry values.

Triage scores expose contributing signals such as restricted entry (+40), after hours (+20), repeat visit (+10) and matched airborne monitoring (+5). They are illustrative engineering choices with no calibrated probability interpretation. Hard rules preserve their own severity. Incident keys and persistent latches prevent duplicate notifications; session review preserves the original decision and evidence.


---

## Experiments and measured results

**Temporal memory.** On sustained midnight presence, a stateless rule emitted 19 notifications. The temporal rule emitted one at F011. A brief stationary sighting produced 1 versus 0. Two sightings with a nine-minute gap produced 2 versus 0. The sparse case leaves the subject’s activity during the gap unknown. This comparison changes both dwell tracking and duplicate suppression.

**Verified identity.** With identical 26-frame inputs, disabling the guard exemption produced four alerts. Enabling it produced three alerts and one documented suppression. The person, van and battery alerts retained their evidence. Input fingerprints, trigger frames and the settings for both runs are in data/experiment_results.json.

**Detector selection.** Two official YOLOX ONNX exports were run on CPU using two inference threads. Five visually inspected, approximately hand-boxed SUV samples (frames 37, 85, 133, 157 and 181) were checked against the predicted vehicle boxes. The match criterion was intersection-over-union of at least 0.5. At thresholds 0.30, 0.50 and 0.75, both models matched the foreground target on all five frames. At 0.30, both also predicted one other vehicle on each frame; the scene contains a parked background car. These target-only reference boxes do not support a dataset-wide precision or recall estimate.

| Model | File size | Warm median per reviewed frame | Peak validation-process RSS | Target IoU range at 0.30 |
|---|---:|---:|---:|---:|
| YOLOX-Tiny, 416 px | 20.2 MB | 90.1 ms | 151 MiB | 0.958–0.992 |
| YOLOX-S, 640 px | 35.9 MB | 291.1 ms | 220 MiB | 0.960–0.974 |

Measurements used a Linux x86-64 environment reporting AMD EPYC 7763 and Python 3.12.16. The latency includes per-frame preprocessing, ONNX inference and filtering. RSS includes the validation process. Tiny was selected because it met the clip-specific detection check with lower measured cost. ONNX Runtime avoids a training framework or runtime model download. Individual box matches are included under video_demo/.

**Tracking and sampling.** The 1280 × 720 H.264 stream has 240 decoded frames at 24 fps. At the default 6 Hz, the moving SUV retained T002 on 58 of 60 samples and supported one inward crossing. The background car appeared under two IDs around occlusion. The run therefore had three track IDs for two visually identifiable vehicles. A simple overlap-association baseline also found the single crossing and used two IDs on this clip. ByteTrack did not improve every metric.

| Sample rate | Analyzed frames | Wall time for complete analysis | Track IDs | Restricted alerts |
|---|---:|---:|---:|---:|
| 3 Hz | 30 | 6.50 s | 2 | 1 |
| 6 Hz | 60 | 9.07 s | 3 | 1 |
| 12 Hz | 120 | 17.34 s | 2 | 1 |

The 12 Hz run triggered at frame 167 (6.92 s); the 3 and 6 Hz runs triggered at frame 169 (7.00 s). Host load affects these single-run times. Differences between trigger times reflect sampling density. Independent frame-accurate ground truth for the crossing instant was unavailable.

---

## Coverage, reproduction and limitations

| Scenario | Evidence available in this release |
|---|---|
| Restricted warehouse entry | Actual pixel inference on the supplied generated clip; saved source evidence and one video alert. |
| Multiple sightings, exits and re-entry | Simulated truck replay and controlled outside/inside trajectory tests, including re-entry and deduplication. |
| Gate loitering and verified guard | Simulated night patrol and controlled clock/gap tests. The ten-second clip cannot establish five minutes of dwell. |
| Perimeter intrusion and stationary vehicle | Controlled trajectories and observations exercise policy outputs. No independently filmed perimeter or prolonged-parking case was supplied. |
| Person–vehicle interaction | Controlled model outputs exercise proximity recording. Evidence describes apparent proximity only. |
| Telemetry fusion and human review | Controlled tests cover stale readings, mismatched clips/zones, priority factors and persisted review state. Field telemetry was unavailable. |

**Verification and failure modes.** All 48 tests passed. Four operator-view checks extend the 44-test baseline and exercise sequential playback, filtered event search, a fresh analysis through the upload path, and absent or corrupt evidence. The final suite checks the original simulator, SQLite consistency, replay retries, guard policy, analyst evidence, invalid video, real detector inference, direction, no-crossing cases, photo evidence and session-level review. Both Streamlit pages loaded in the app test environment. The app supports locally installed Ollama; response-contract tests used controlled model output. A live LLM session, moving-camera accuracy, a public deployment and a narrated walkthrough remain unverified.

One video is insufficient to establish performance across properties, weather or occlusion. A bounding box can wobble or shift behind a post. Bottom-centre is only an estimate of physical contact. Polygon membership and metre-scale proximity require calibration. Fixed boundaries assume a stable camera. The system does not identify people across cameras, infer criminal intent, read plates, or command a drone. For a moving drone, evaluate stabilization and BoT-SORT on additional annotated footage before enabling fixed-boundary rules.

**Scalability.** The demo analyzes uploads on CPU and stores each run separately. A larger deployment would queue jobs per camera, retain evidence with explicit storage limits and index events by camera and time. The 6 Hz timing measures one clip on one host.

**Reproduce.** Launch app.py using the README. Warehouse Patrol plays 26 frames in sequence. Video Analysis combines source preview, a draggable gate with keyboard coordinates, and evidence review. Open the demo and compare the saved run with Analyze footage. In Event index choose car, T002, Restricted entry and 6–8 s. Inspect F0157 and F0169, then open Validation for the saved release checks. Run the full unittest suite, experiments.py and video_validation.py. The CLI creates a fresh SQLite database, source JPEGs, overlay JPEGs, results.json and a sampled H.264 video for each new run.

**Engineering process.** The candidate specified the physical gate, target scenarios, evidence requirements and release constraints. Codex implemented and ran the simulator regression suite, detector comparison, tracking experiments, rules, UI and packaging. The user previously verified the simulator baseline on Windows. A notable correction during development was suppressing high-overlap car/truck predictions for the same visible vehicle. A useful next experiment is a blind evaluation on additional clips with pre-labelled gate crossings, occlusions and negative examples. Record the candidate’s own test observations and narration before submission.

**Sources.** The bundled model is an unmodified official Megvii YOLOX release. Its source, checksum and upstream license notice are in models/NOTICE.md. ByteTrack is supplied by supervision 0.25.1. The model comparison is reproducible from the included reference rectangles and JSON results.
