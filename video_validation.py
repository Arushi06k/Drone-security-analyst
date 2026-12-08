"""Compare YOLOX exports on five visually reviewed frames of the supplied generated clip."""
import argparse
import json
import platform
import statistics
import time
from pathlib import Path
import av
from core.vision_detector import DEFAULT_MODEL, Detector, iou

# Approximate manual SUV rectangles on raw frames, measured on a 640 x 360 review sheet.
REFERENCE={37:(0,141,118,238),85:(14,140,287,256),133:(151,141,435,253),
           157:(259,137,505,246),181:(350,136,568,235)}


def compare(model):
    detector=Detector(model)
    frames=[]
    with av.open(str(Path(__file__).parent/"video_demo/car_entering.mp4")) as clip:
        for number,frame in enumerate(clip.decode(video=0),1):
            if number in REFERENCE:
                frames.append((number,frame.to_image()))
    detector.detect(frames[0][1])
    elapsed=[]
    rows=[]
    for n,img in frames:
        start=time.perf_counter()
        predictions=detector.detect(img,.25)
        elapsed.append(time.perf_counter()-start)
        box=[v*2 for v in REFERENCE[n]]
        for threshold in [.3,.5,.75]:
            candidates=[d for d in predictions if d["confidence"]>=threshold and d["label"] in ["car","truck","bus"]]
            best=max((iou(box,d["box"]) for d in candidates),default=0)
            rows.append(dict(frame=n,threshold=threshold,target_iou=round(best,3),target_hit=best>=.5,
                             other_vehicle_predictions=len(candidates)-int(best>=.5)))
    result=dict(model=model.name,bytes=model.stat().st_size,platform=platform.platform(),
                median_ms=round(statistics.median(elapsed)*1000,1),rows=rows)
    try:
        import resource
        result["process_peak_rss_platform_units"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except ImportError:
        pass
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    args=p.parse_args()
    print(json.dumps(compare(args.model),indent=2))
