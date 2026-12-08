"""Paired, repeatable comparisons of warehouse alert policies."""
import argparse
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from core.alert_engine import Policy
from core.context_engine import ContextEngine
from simulator.generator import generate_frames


def single_frame(frames, policy):
    """Immediate notification per stationary person sighting at the gate after hours."""
    rows = []
    local = timezone(timedelta(minutes=policy.utc_offset_minutes))
    for frame in frames:
        hour = datetime.fromisoformat(frame["timestamp"]).astimezone(local).hour
        if frame["zone"] != "Z01" or policy.night_end_hour <= hour < policy.night_start_hour:
            continue
        for obj in frame["objects"]:
            if obj["attributes"].get("type") == "person" and obj["action"] == "stationary":
                rows.append(dict(subject=obj["track_id"], frame_id=frame["frame_id"],
                                 disposition="alert", rule="gate_loitering"))
    return rows


def temporal(frames, policy):
    with TemporaryDirectory() as temp:
        engine = ContextEngine(Path(temp) / "run.sqlite", policy=policy)
        engine.ingest_many(frames)
        return engine.decisions()


def signature(frames):
    return sha256(json.dumps(frames, sort_keys=True).encode()).hexdigest()


def run():
    full = generate_frames()
    policy = Policy()  # Pin the reference policy independently of local CLI config edits.
    unknown = deepcopy(full[:19])
    for frame in unknown:
        frame["objects"] = [obj for obj in frame["objects"] if obj["track_id"] == "PER-001"]
        frame["caption"] = "One person stands at the main gate."
    brief = deepcopy(unknown[:2])
    brief[1].update(objects=[], caption="The gate view is empty.")
    cases = {"sustained": unknown, "brief": brief, "gap": [unknown[0], unknown[-1]]}
    # Independent episode labels specify the first eligible frame for an operator alert.
    labels = {"sustained": ["F011"], "brief": [], "gap": []}
    a = {}
    for name, frames in cases.items():
        a[name] = dict(frame_ids=[f["frame_id"] for f in frames], input_sha256=signature(frames),
                       expected_alert_frames=labels[name], single_frame=single_frame(frames, policy),
                       temporal=temporal(frames, policy))
    b = {}
    for name, enabled in (("exemption_off", False), ("exemption_on", True)):
        variant = replace(policy, exempt_verified_guards=enabled)
        b[name] = dict(input_sha256=signature(full), policy=asdict(variant),
                       decisions=temporal(full, variant))
    return dict(policy=asdict(policy), max_gap_seconds=60, experiment_a=a, experiment_b=b)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/experiment_results.json"))
    args = parser.parse_args()
    result = run()
    for case, row in result["experiment_a"].items():
        actual = [x["frame_id"] for x in row["temporal"] if x["disposition"] == "alert"]
        print(f"A {case:10} single-frame={len(row['single_frame'])} temporal={len(actual)} "
              f"expected={row['expected_alert_frames']} actual={actual}")
    for name, row in result["experiment_b"].items():
        decisions = row["decisions"]
        alerts = sum(d["disposition"] == "alert" for d in decisions)
        print(f"B {name:15} alerts={alerts} suppressed={len(decisions)-alerts}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Evidence saved to {args.output}")


if __name__ == "__main__":
    main()
