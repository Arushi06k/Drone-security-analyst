"""Read-only analyst over the visible replay. Every positive claim has source frames."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Answer:
    text: str
    evidence: tuple = ()
    subject: str = ""


def cited(text, ids, subject=""):
    return Answer(text, tuple(dict.fromkeys(ids)), subject)


def summary_facts(frames, decisions):
    facts = []
    for d in decisions:
        rule, subject = d["rule"], d["subject"]
        if d["disposition"] == "suppressed":
            message = f"the verified on-duty guard {subject} was exempted"
        elif rule == "gate_loitering":
            message = f"{subject} triggered an after-hours gate loitering alert"
        elif rule == "restricted_entry":
            message = f"{subject} entered the restricted warehouse"
        else:
            message = f"{subject} triggered a low-battery warning"
        facts.append(cited(message, d["evidence"]))
    if frames and not facts:
        facts.append(cited("the latest observation shows " + frames[-1]["caption"].rstrip("."),
                           [frames[-1]["frame_id"]]))
    return facts


def summary(frames, facts):
    if not frames:
        return Answer("The patrol has no processed frames yet.")
    clauses = [f.text for f in facts]
    body = ", ".join(clauses[:-1]) + ", and " + clauses[-1] if len(clauses) > 2 else " and ".join(clauses)
    return cited(f"Across {len(frames)} processed frames, {body}.",
                 [fid for fact in facts for fid in fact.evidence])


def model_summary(frames, facts, model):
    """Let a local model select the lead incident. Render only verified clauses."""
    if len(facts) < 2:
        return summary(frames, facts)
    prompt = ("Choose the single most urgent verified fact to lead a patrol briefing. "
              "Return JSON with one integer field named lead. Facts: " +
              json.dumps(dict(enumerate(f.text for f in facts))))
    request = Request("http://127.0.0.1:11434/api/generate",
                      data=json.dumps(dict(model=model, prompt=prompt, format="json",
                                           stream=False)).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=12) as response:
        lead = json.loads(json.loads(response.read())["response"])["lead"]
    if type(lead) is not int or not 0 <= lead < len(facts):
        raise ValueError("model returned an invalid fact number")
    return summary(frames, [facts[lead], *facts[:lead], *facts[lead+1:]])


def answer(question, frames, events, decisions, previous_subject=""):
    if not frames:
        return Answer("Process a frame first so there is evidence to search.")
    q = " ".join(question.casefold().strip(" ?.!").split())
    tracks = {}
    for frame in frames:
        for obj in frame["objects"]:
            tracks.setdefault(obj["track_id"], []).append((frame, obj))
    if q in {"what objects were in the video", "what objects were observed", "what did you see",
             "which objects were seen", "list objects"}:
        labels, evidence = [], []
        for subject, sightings in tracks.items():
            frame, obj = sightings[0]
            attrs = obj["attributes"]
            label = attrs.get("model") or attrs.get("role") or attrs.get("type", "object")
            labels.append(f"{subject} ({label})")
            evidence.append(frame["frame_id"])
        return cited("Observed tracks: " + ", ".join(labels) + "." if labels else
                     "No tracked objects in the processed frames.", evidence)
    if q in {"what happened", "summarize the patrol", "give me a summary"}:
        return summary(frames, summary_facts(frames, decisions))

    fid = re.fullmatch(r"(?:what happened (?:in|at) |show (?:frame )?)?(f\d+)", q)
    if fid:
        key = fid[1].upper()
        frame = next((f for f in frames if f["frame_id"] == key), None)
        if frame is None:
            return Answer("That frame is outside the processed replay.")
        notes = [f"{d['subject']}: {d['reason']}" for d in decisions if d["frame_id"] == key]
        return cited(" ".join([frame["caption"], *notes]), [key])

    aliases = {"truck": "VEH-001", "ford": "VEH-001", "van": "VEH-002",
               "guard": "PER-002", "battery": "DRONE-001"}
    explicit = re.findall(r"\b(?:veh|per|drone)-\d+\b", q)
    subjects = set(s.upper() for s in explicit)
    subjects.update(v for k, v in aliases.items() if re.search(r"\b" + k + r"\b", q))
    if len(subjects) > 1:
        return Answer("Please ask about one subject at a time.")
    subject = next(iter(subjects), "")
    if not subject and re.search(r"\b(it|its|that vehicle|that person|they|their)\b", q):
        subject = previous_subject
    if subject and re.fullmatch(r"(?:where|when) was .+ last (?:seen|spotted)", q):
        if subject not in tracks:
            return Answer("There are no sightings of that track in the processed frames.")
        frame, _ = tracks[subject][-1]
        local = datetime.fromisoformat(frame["timestamp"]).astimezone(
            timezone(timedelta(hours=5, minutes=30)))
        location = frame.get("telemetry", {}).get("location", frame["zone"])
        return cited(f"{subject} was last seen at {location} at {local:%H:%M:%S} IST.",
                     [frame["frame_id"]], subject)
    if re.fullmatch(r"(?:how many times did .+ (?:enter|exit)|when did .+ (?:enter|exit)|"
                    r"how many (?:entries|exits) (?:did .+ (?:make|have)|for .+))", q) and subject:
        if subject not in tracks:
            return Answer("There are no sightings of that track in the processed frames.")
        kind = "exit" if "exit" in q else "entry"
        hits = [e for e in events if e["track_id"] == subject and e["kind"] == kind]
        times = [datetime.fromisoformat(e["timestamp"]).astimezone(
            timezone(timedelta(hours=5, minutes=30))).strftime("%H:%M") for e in hits]
        noun = "entries" if kind == "entry" else "exits"
        return cited(f"{subject} has {len(hits)} recorded main-gate {noun}" +
                     (f" at {', '.join(times)} IST." if times else "."),
                     [e["frame_id"] for e in hits], subject)
    if q in {"what alerts were raised", "list alerts", "what alerts fired"}:
        rows = [d for d in decisions if d["disposition"] == "alert"]
    elif subject and re.fullmatch(r"(?:why was .+ (?:exempted|suppressed|flagged)|"
                                  r"what (?:alert|decision) was recorded for .+|"
                                  r"what happened to .+)", q):
        rows = [d for d in decisions if d["subject"] == subject]
    else:
        return Answer("I can look up objects, gate crossings, recorded decisions, or a frame ID. "
                      "Try “What happened in F011?”")
    if not rows:
        return Answer("No matching decision has been recorded in the processed frames.", (), subject)
    return cited(" ".join(f"{d['severity']} · {d['subject']}: {d['reason']}" for d in rows),
                 [fid for d in rows for fid in d["evidence"]], subject)
