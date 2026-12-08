"""Run the same analysis as the Streamlit video page and retain SQLite and JPEG evidence."""
import argparse
from pathlib import Path
from datetime import datetime
from core.video_pipeline import analyze
from core.video_tracks import Gate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("clip",type=Path)
    p.add_argument("--output",type=Path,required=True,help="Fresh directory for this run")
    p.add_argument("--gate",type=float,nargs=4,default=[.38,.565,.79,.755],metavar=("AX","AY","BX","BY"))
    p.add_argument("--inside-sign",type=int,choices=[-1,1],default=-1)
    p.add_argument("--mode",choices=["warehouse","perimeter"],default="warehouse")
    p.add_argument("--hz",type=int,default=6)
    p.add_argument("--confidence",type=float,default=.30)
    p.add_argument("--start",type=datetime.fromisoformat,help="Trusted ISO recording start with UTC offset")
    p.add_argument("--dwell",type=int,default=300)
    args=p.parse_args()
    a,b,c,d=args.gate
    result=analyze(args.clip.read_bytes(),args.output,gate=Gate((a,b),(c,d),args.inside_sign),
                   mode=args.mode,hz=args.hz,confidence=args.confidence,start=args.start,dwell=args.dwell)
    print(f"{len(result['samples'])} analyzed frames, {len(result['decisions'])} decisions.")
    for row in result["decisions"]:
        print(row["severity"],row["rule"],row["subject"],row["evidence"])

if __name__=="__main__":
    main()
