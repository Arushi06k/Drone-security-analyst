---
title: "Drone Security Analyst"
subtitle: "Module architecture and verified warehouse replay"
date: "8 December 2026 | Integrated release"
---

## Final integrated video architecture · 8 December 2026

Warehouse Patrol exposes the simulated replay. Video Analysis combines preview, calibration, detector execution and evidence review for both bundled and uploaded footage. Both paths use the shared context and alert engines.

| Module | Data and decision boundary |
|---|---|
| app.py and views/warehouse.py | Route the two pages and run timed patrol playback. The UI filters a cached deterministic replay by the current frame, including its evidence and analyst queries. |
| views/video.py and ui_gate/index.html | Decode a timestamped preview once per clip in the session. Drag gate endpoints on the first source frame or enter coordinates by keyboard. Settings and source content determine which report is eligible for display. |
| ui_common.py | Render consistent severity cards. Validate and pass JPEG bytes to Streamlit on reruns. Missing or corrupt evidence produces an operator-visible message. |
| core/vision_detector.py | Original PyAV RGB frame → YOLOX-Tiny ONNX inference → class-filtered source-pixel boxes, confidences and dimensions through the enclosing sample record. |
| core/video_tracks.py | Per-session ByteTrack association pools for people and vehicles; finite signed-line geometry; motion and missing-observation handling. A simple overlap matcher remains an experimental baseline. |
| core/spatial.py | Validates normalized user polygons. Matches clip-relative sidecar samples by source, zone and backward-only one-second time tolerance. |
| core/video_pipeline.py | Assembles zone-specific object observations, calls the existing engine, indexes source frame references, captures actual source samples and overlays, and renders a sampled annotated MP4. No recording clock is assumed. |
| core/triage.py and core/review.py | Computes a descriptive factor breakdown and maintains a separate operator review record. Severity remains a hard-rule outcome. |
| core/video_analyst.py | Bounded queries about crossings, tracks, night activity, gate dwell and decisions. Optional Ollama routing selects an enumerated lookup. |
| video_validation.py | Five approximate target labels and threshold sweep to compare official tiny and small detector exports under identical inputs. |

The final report in docs/release accompanies runnable evidence in video_demo/verified. The six scenario coverage matrix distinguishes pixel-tested, simulated and controlled results. Public hosting and the candidate’s own narration are separate submission steps.

### Evaluator-facing event index

After analysis, core/video_event_index.py joins recorded transitions and policy decisions to their source samples and materializes the rows in SQLite. Indexes support inclusive elapsed time, object class, track and event filters. A crossing and its restricted-entry decision share one row. Other events at the same timestamp remain visible. The one-sentence summary selects the highest-severity alert, describes the action and cites its evidence. The Validation tab exposes the saved release checks.

## Development record

The following sections document the earlier simulation, analyst and preview milestones in sequence. The technical report in docs/release gives the current measurements.

## What the owner can verify

A property owner can replay a patrol, distinguish repeat visits from repeated sightings, and inspect the observations supporting an alert. Three requirements guide this build: retain each frame and its telemetry, derive events across time, and give every alert an operator action and evidence IDs.

The prototype accepts simulated object identities and actions. It exercises reasoning downstream of perception. It uses Python’s standard library and SQLite, with a single simulated property and camera feed per database.

## Modules and ownership

| Module | Input and output | Engineering decision |
|---|---|---|
| Scenario fixtures · simulator/scenarios.py | Five planted scenarios produce captions, tracks and telemetry in five warehouse zones. | Two people share the same frames and stationary behavior. Explicit simulated verification lets us test the guard exception while holding behavior constant. |
| Frame generator · simulator/generator.py | Orders observations, assigns stable frame IDs and writes JSON and CSV. | The monitoring path can call generate_frames() directly. Fixed timestamps and IDs make test failures reproducible. |
| Context and event tracking · core/context_engine.py | Each frame updates track snapshots and emits first sightings, zone changes, gate crossings and repeat visits. | Track ID supplies identity. A gate crossing requires an explicit action. A stationary episode can extend between observations at most 60 seconds apart in the same zone. |
| Alert rules · core/alert_engine.py | Updated snapshots, current-frame attributes and telemetry produce persisted decisions. | Deterministic policies expose the trigger and evidence. The operator can investigate the recommendation. |
| Policy settings · config/alert_rules.json | Supplies validated thresholds, hours, property offset, restricted zone and guard exemption to the replay. | SQLite records the policy used. Use a fresh database to compare settings while retaining the original results. |
| Persistence and retrieval · SQLite via ContextEngine | Stores raw frames, object-to-frame links, track history, events, rule state and decisions. | A single transaction per frame keeps the derived records consistent with the input. ContextEngine.decisions() returns the chronological audit log. |
| Replay entry point · replay.py | Feeds the simulator output through the engine and displays persisted decisions in local time. | The CLI works on a laptop without credentials or a running model service. |
| Regression tests · tests/ | Exercise simulation, temporal memory, rule boundaries, replay and storage failures. | Hand-specified expectations are independent of the alert engine’s output. |

## Follow one frame through the system

At 00:06 IST, F011 reports two stationary people at Z01. F001 first placed both there at 00:01. The ten 30-second intervals between those frames total 300 seconds. The context engine supplies the stationary start and current evidence IDs. The alert engine applies the overnight time window, then checks the current frame for verification, role and duty status.

The same transaction records a HIGH alert for PER-001 and an INFO suppression for PER-002. One frame can therefore support two different decisions. Later stationary sightings in the same episode add searchable frames without duplicating the original alert. The logged endpoints identify the span. The intermediate observations can be retrieved through frame_objects and frames.

A parked truck illustrates the difference between an observation, an event and an alert. F021 records the truck parked. F023 provides evidence for its second gate entry. Neither triggers a security alert under the current policy.

## Alert policies and episode boundaries

**Gate loitering.** At Z01, raise HIGH when a person accumulates at least 300 stationary seconds within the 22:00–06:00 property-local window (UTC+05:30). If the episode starts before 22:00, count only the overlap. At 06:00 the window closes. Movement, a same-zone frame omitting the person, a zone change or an observation gap over 60 seconds breaks the stationary episode. Missing camera coverage elsewhere supplies no absence evidence.

**Verified guard.** After the same dwell threshold, suppress the notification only when the trigger frame explicitly says verified=true, role=security_guard and on_duty=true. Save an INFO decision with the reason and frames. Missing current verification permits a HIGH alert even after a previous suppression. This exemption applies only to gate loitering.

**Restricted crossing.** An explicit entry action into Z03 raises CRITICAL. An observation of a van already inside does not establish a crossing. Repeated entry labels are deduplicated until an explicit exit or sighting of the same track in another zone. The rule asks the operator to verify authorization.

**Low battery.** Evaluate telemetry even on empty frames. At or below 15%, warn once per drone. A reading of at least 20% rearms the warning. Separate thresholds keep readings fluctuating near 15% from producing repeated notifications. The recommendation requests operator review of return-to-dock status. The prototype sends no flight commands.

## Storage, retries and scale

Frames are keyed by frame ID and indexed by UTC timestamp. Frame_objects is keyed by track ID and frame ID for object searches. Tracks stores current snapshots, including the zone history. Context_events points to the triggering frame. Decisions stores rule, subject, severity, disposition, episode, trigger frame, evidence IDs, reason and recommendation. Active_conditions persists restricted-entry and battery episode state across restarts.

An identical replayed frame is a no-op. A conflicting frame ID or an unseen late frame is rejected. Invalid policy input during ingestion rolls back that frame’s changes. Existing context-only databases reconstruct historical decisions once, in timestamp order, using temporary track snapshots. The original events remain intact.

A single SQLite writer is sufficient for the demo. For larger deployments, partition streams by property and feed, namespace track IDs, and define how observations from overlapping cameras are associated. Late-arriving data would need a buffering or correction policy. These are design extensions.

## Observed results

The 26-frame fixture produced the following stored decisions.

| Time (IST) | Subject | Outcome | Evidence |
|---|---|---|---|
| 00:06 | PER-001 | HIGH · gate loitering | F001, F011 |
| 00:06 | PER-002 | INFO · verified guard suppression | F001, F011 |
| 12:05 | VEH-002 | CRITICAL · restricted entry | F025 |
| 16:30 | DRONE-001 | WARNING · battery at 15% | F026 |

The suite passed 20 tests in the development environment using Python 3.12. The candidate previously confirmed the preceding 11-test milestone on Windows with Python 3.11. The new suite verifies decision evidence, replay after restart, overnight timing, guard verification loss, changed settings, battery recovery, restricted-zone re-entry, transaction rollback and historical backfill. Results describe behavior on simulation fixtures. Real camera detection accuracy has not been measured.

## Experiment architecture

The question for the operator is when a notification becomes justified. Experiment A varies the decision method. Experiment B holds the decision method fixed and varies one identity-policy flag. Neither experiment changes the deployed replay policy or writes to its database.

| Stage | Implementation and purpose |
|---|---|
| Prepare paired inputs | experiments.py calls the existing generator. A extracts the unknown person from the midnight sequence and creates three named fixtures. B uses the complete 26-frame warehouse replay. |
| Run alternatives | A sends each fixture to a stateless Python rule and the production ContextEngine. B sends identical frames to the production engine twice, changing only exempt_verified_guards. Each temporal run starts with a fresh temporary SQLite database. |
| Collect evidence | The runner records policy settings, input fingerprints, trigger frames and actual decisions in data/experiment_results.json. A also records expected trigger frames and each fixture’s frame IDs. Compare IDs within each case. |
| Check conclusions | tests/test_experiments.py checks A against independently specified trigger frames. For B it checks the paired input fingerprints, configuration difference, guard evidence and decisions for every other subject. |

### A · When does sustained presence warrant an alert?

Both rules evaluate stationary people in Z01 during the same overnight hours. All subjects in A are unverified. The baseline emits on each matching frame. The production engine requires 300 supported seconds, breaks continuity at gaps longer than 60 seconds and emits once per episode. The comparison measures these temporal behaviors together.

| Fixture | Expected operator alert | Single-frame notifications | Temporal notifications |
|---|---|---|---|
| Sustained · F001–F019, 30 seconds apart | One at F011 | 19, beginning at F001 | 1 at F011 (00:06 IST) |
| Brief stop · stationary at F001, empty at F002 | None | 1 at F001 | 0 |
| Coverage gap · only F001 and F019, nine minutes apart | None on available evidence | 2 at F001 and F019 | 0 |

The stateless rule fired five minutes before the dwell threshold on the sustained case and also fired in both negative cases. The temporal rule matched all three expected trigger lists. The 22 baseline notifications include repeated observations from the same episode. A gap leaves the person’s actual activity unknown, so the evidence does not justify a dwell alert.

### B · What does verified identity change?

The full replay includes two people with identical stationary spans. The expected change is one guard notification becoming one audited suppression at F011. The unknown person, restricted van crossing and battery warning should keep their original evidence and outcomes.

| Policy | Loitering alerts | Other alerts | Total notifications | Guard decision |
|---|---:|---:|---:|---|
| Exemption disabled | 2 | 2 | 4 | HIGH at F011 |
| Exemption enabled | 1 | 2 | 3 | INFO suppression at F011 |

Both runs cited F001 and F011 for the guard. The unknown person still raised HIGH at F011. The van and battery triggers remained F025 and F026. The audit record lets a reviewer inspect why the notification count fell. This result assumes the simulated identity, role and duty fields are trustworthy.

### Interpretation and reproduction

These hand-built fixtures verify specific failure modes. They do not estimate real-world accuracy. A future experiment could separate the effects of the five-minute threshold and duplicate suppression by adding a third policy. Real patrol footage would also require evaluating missed detections, track identity and ambiguous motion.

From the project root, run `py -3.11 -m experiments` to regenerate the evidence, then `py -3.11 -m unittest discover -s tests -v`. The development run passed all 22 tests, including the two experiment tests. The 20-test figure in the earlier milestone describes that earlier run.

## Reviewer dashboard

The Streamlit entry point, app.py, opens the completed patrol. Restart clears the visible replay, Next frame advances one observation and Show full patrol restores all 26 frames. The decisions tab displays recommendations, guard exemptions and source evidence. Search accepts frame IDs, track IDs, zones or caption text and inclusive local times. Matching frames show their raw simulated attributes and any associated events or decisions.

The browser session holds a replay position. dashboard_data.py sends only that prefix through the existing engine in a temporary SQLite file and reads the resulting records. Each rerun reconstructs the small demo. This keeps concurrent visitors independent and prevents future evidence from appearing early. A larger stream would benefit from persistent snapshots to avoid repeated processing.

Twenty-four unit tests passed. A separate Streamlit interaction test verified first load, truck search, restart, eleven steps through F011 and restoration of the full patrol. Public deployment remains pending.

## Read-only analyst

The dashboard passes the current SQLite replay snapshot into core/analyst.py. A one-sentence summary reports triggered incidents and exemptions. Before the first decision, it describes the latest observation. Every factual reply carries the IDs of frames available at that replay position.

The analyst resolves supported questions into lookups over tracked objects, gate events, decisions or a frame ID. A follow-up such as “When did it exit?” inherits the subject of the preceding answer. The conversation is session-local and clears when the replay changes. Out-of-scope questions prompt the user to choose an indexed query. Frame evidence opens inside the conversation.

Standard mode runs without a model. Optional local Ollama mode asks a model to choose the most urgent verified fact as the lead of the briefing. The application validates the returned index and renders all facts from the snapshot. Alert policy and database writes stay in the original pipeline. This milestone passed 28 unit tests and a Streamlit interaction check covering truck entries, follow-up exit time, guard verification and replay reset. The model response contract was tested with a stub. A live model run remains unverified.

## Next milestone and development record

1. Launch app.py locally. Search VEH-001 to inspect both gate entries and open F011 to explain the two person decisions.
2. Rehearse a fresh-session replay before recording.
3. Deploy the app with bundled fixtures. Open the public link signed out, replay from a fresh session, and confirm search and evidence work. Check that one visitor’s replay controls do not reset another’s session.
4. Finish the short submission report using the measured tables. Record a 5–8 minute walkthrough in your own voice. A six-minute version can spend about five minutes on the live replay and evidence, then one minute on your prompts, testing decisions and limitations. Verify all three submission links before the deadline.

Codex extended the existing Python context engine, implemented the rules, wrote regression tests and executed the replay. The candidate selected the scenarios and requested a deterministic, evidence-based architecture. Keep a personal record of the local test output, policy changes and decisions you can explain during the walkthrough.

Codex implemented and ran the paired experiment runner and its regression tests in this milestone. The generated JSON preserves the observations behind the reported counts.

## MP4 intake milestone

The Streamlit preview page supplies uploaded bytes to core/video_intake.py. PyAV decodes the first video stream. The sampler subtracts the first decoded presentation timestamp and returns clip-relative seconds, the source frame number and a JPEG thumbnail. Two new tests exercise a generated MP4 and invalid input. The 30-test suite passed. The preview currently provides visual evidence for manual inspection.

The next adapter will consume decoded frames before thumbnail resizing, detect people and vehicles, associate anonymous track IDs within each clip, and emit normalized observations to the shared context and policy code. A fixed-camera pilot needs an operator-defined zone boundary, direction, and recording start time for after-hours rules. Battery and verified identities require separate trusted inputs. Moving-drone footage needs camera-motion compensation or georeferenced zones before stationary or crossing claims are defensible. A 30–90 second pilot can demonstrate a crossing. The production five-minute dwell threshold requires a longer capture or a separately labeled short-threshold test policy.

