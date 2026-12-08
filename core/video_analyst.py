"""Bounded evidence questions over a single video result."""
import re
from datetime import datetime,timedelta,timezone
from .analyst import Answer,cited


def video_answer(question, report):
    q=question.lower().strip()
    samples=report["samples"]
    events=report["events"]
    decisions=report["decisions"]
    track=re.search(r"\bT\d{3,}\b",question.upper())
    track=track[0] if track else None
    if any(w in q for w in ("after 10","after 22","after-hours","today")) and not report["clock"]:
        return Answer("This clip has elapsed time only. A trusted recording start is needed for that question.")
    if "today" in q and report["clock"]:
        origin=datetime.fromisoformat(report["clock"])
        local=timezone(timedelta(minutes=330))
        day=origin.astimezone(local).date()
        samples=[s for s in samples if (origin+timedelta(seconds=s["seconds"])).astimezone(local).date()==day]
    if "after 10" in q or "after 22" in q:
        origin=datetime.fromisoformat(report["clock"])
        hits=[s for s in samples if (origin+timedelta(seconds=s["seconds"])).astimezone(timezone(timedelta(minutes=330))).hour>=22 and
              any(o["zone"]=="Z03" for o in s["objects"])]
        return cited(f"{len(hits)} sampled frames show restricted-zone activity from 22:00 onward "
                     "in property time (UTC+05:30).",[s["frame"] for s in hits])
    if "longest" in q and ("person" in q or "gate" in q):
        active,best={},{}
        for s in samples:
            subjects={o["track"] for o in s["objects"] if o["label"]=="person" and o["zone"]=="Z01"
                      and o["action"]=="stationary"}
            active={k:v for k,v in active.items() if k in subjects and s["seconds"]-v[2]<=1.5/report["hz"]}
            for k in subjects:
                t,f,_=active.get(k,(s["seconds"],s["frame"],s["seconds"]))
                active[k]=(t,f,s["seconds"])
                dur=s["seconds"]-t
                if k not in best or dur>best[k][0]:
                    best[k]=(dur,f,s["frame"])
        if not best:
            return Answer("No supported stationary-person episode at the gate.")
        k=max(best,key=lambda k:best[k][0])
        seconds,first,last=best[k]
        return cited(f"{k} has the longest supported gate dwell, {seconds:.2f} seconds.",[first,last],k)
    if ("enter" in q or "cross" in q or "visit" in q) and not ("why" in q or "after" in q):
        vehicle="vehicle" in q or "car" in q
        kind="exit" if "exit" in q else "entry"
        matches=[(s,o) for s in samples for o in s["objects"] if o["action"]==kind and o["before"]
                 and (not track or o["track"]==track) and (not vehicle or o["label"]!="person")]
        ids=sorted({o["track"] for _,o in matches})
        return cited(f"{len(matches)} observed {kind} crossing(s) from {len(ids)} track(s)"
                     + (": "+", ".join(f"{o['track']} at {s['seconds']:.2f} s" for s,o in matches) if matches else "")+".",
                     [fid for s,o in matches for fid in (o["before"],s["frame"])])
    if any(w in q for w in ("summary","summar","incident","alert","priority","why")):
        rows=[d for d in decisions if not track or d["subject"].endswith("-"+track)]
        if not rows:
            return Answer("No matching policy decision was recorded in this clip.")
        return cited(" ".join(f"{d['subject'].split('-')[-1]} · {d['severity']}: {d['reason']} "
                              f"({d['triage']['points']} illustrative triage points)." for d in rows),
                     [f.split("/")[0] for d in rows for f in d["evidence"]])
    if "object" in q or "last seen" in q:
        latest={}
        for s in samples:
            for o in s["objects"]:
                if not track or track==o["track"]:
                    latest[o["track"]]=(s,o)
        return cited(" ".join(f"{k} ({o['label']}) last seen at {s['seconds']:.2f} s in {o['zone']}."
                              for k,(s,o) in latest.items()) or "No matching track.",
                     [s["frame"] for s,_ in latest.values()])
    return Answer("Ask about entries, observed objects, longest gate dwell, restricted-zone activity after 22:00 or alert reasons.")


def model_question(question, report, model):
    """A model can route a paraphrase only to an enumerated query with retained evidence."""
    from urllib.request import Request,urlopen
    import json
    intents=["How many vehicles entered?", "What objects were seen?",
             "Which person remained stationary at the gate longest?",
             "Was there restricted-zone activity after 22:00?", "Summarize all incidents."]
    prompt=("Classify this question into a look-up. Return JSON with an integer named index. "
            "Use -1 if unsupported. Choices: "+json.dumps(dict(enumerate(intents)))+
            " User question: "+json.dumps(question[:240]))
    req=Request("http://127.0.0.1:11434/api/generate",data=json.dumps(
        dict(model=model,prompt=prompt,format="json",stream=False)).encode(),
        headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=12) as response:
        index=json.loads(json.loads(response.read())["response"])["index"]
    if type(index) is not int or not 0<=index<len(intents):
        return Answer("The question could not be mapped to an evidence lookup.")
    track=re.search(r"\bT\d{3,}\b",question.upper())
    query=intents[index]+(" "+track[0] if track else "")
    return video_answer(query,report)
