"""Check decoded video timing, optional audio duration and coarse luminance outliers."""
from __future__ import annotations
import json
from fractions import Fraction
from math import isfinite
from pathlib import Path
from statistics import fmean
from subprocess import check_output
import sys

def probe(exe:Path,clip:Path,selection:list[str],fields:str)->dict[str,object]:
    raw:bytes=check_output([str(exe),"-v","error",*selection,"-show_entries",fields,"-of","json",str(clip)])
    parsed:object=json.loads(raw)
    if not isinstance(parsed,dict):
        raise ValueError(f"Invalid probe output for {clip}")
    return parsed

def timing(exe:Path,clip:Path,rate:Fraction)->list[float]:
    rows:object=probe(exe,clip,["-select_streams","v:0"],"frame=best_effort_timestamp_time").get("frames")
    if not isinstance(rows,list) or not rows:
        raise ValueError(f"No decoded frames in {clip}")
    times:list[float]=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("best_effort_timestamp_time"),str):
            raise ValueError(f"Invalid frame timestamp in {row!r}")
        t:float=float(row["best_effort_timestamp_time"])
        if not isfinite(t) or (times and t<=times[-1]):
            raise ValueError(f"Non-increasing PTS {t} at frame {len(times)+1}")
        times.append(t)
    error:float=max(abs(t-times[0]-float(i/rate)) for i,t in enumerate(times))
    if error>float(.05/rate):
        raise ValueError(f"Constant-rate timeline differs by {error} s from {rate} fps")
    return times

def audio(exe:Path,clip:Path)->list[dict[str,float]]:
    rows:object=probe(exe,clip,["-select_streams","a"],"stream=start_time,duration").get("streams")
    if not isinstance(rows,list):
        raise ValueError(f"Invalid audio probe for {clip}")
    result:list[dict[str,float]]=[]
    for row in rows:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) for k in ("duration","start_time")):
            raise ValueError(f"Missing audio start or duration in {row!r}")
        start,duration=float(row["start_time"]),float(row["duration"])
        if not isfinite(start) or not isfinite(duration) or duration<=0:
            raise ValueError(f"Invalid audio duration or start time: {row!r}")
        result.append({"start":start,"duration":duration})
    return result

def scan(folder:Path,clip:Path,rate:Fraction,count:int,cuts:set[int])->str:
    if rate<=0 or count<3 or any(c<1 or c>count for c in cuts):
        raise ValueError((rate,count,cuts))
    suffix:str=".exe" if sys.platform=="win32" else ""
    fp:Path=folder/("ffprobe"+suffix)
    times:list[float]=timing(fp,clip,rate)
    if len(times)!=count:
        raise ValueError(f"Expected {count} frames, decoded {len(times)}")
    data:bytes=check_output([str(folder/("ffmpeg"+suffix)),"-nostdin","-v","error","-xerror","-i",str(clip),"-map","0:v:0","-vf","scale=64:36:flags=area,format=gray","-fps_mode","passthrough","-f","rawvideo","-"])
    width:int=64*36
    if len(data)!=width*count:
        raise ValueError(f"Expected {count*width} gray bytes, got {len(data)}")
    gray:list[float]=[fmean(data[i:i+width])/255 for i in range(0,len(data),width)]
    change:list[tuple[float,int]]=[(abs(gray[i]-(gray[i-1]+gray[i+1])*.5),i+1)
        for i in range(1,count-1) if i+1 not in cuts and i+2 not in cuts]
    duplicates:list[int]=[i+1 for i in range(1,count) if data[i*width:i*width+width]==data[i*width-width:i*width]]
    return json.dumps(dict(decoded=count,rate=str(rate),start=times[0],duration=times[-1]-times[0]+float(1/rate),
        audio=audio(fp,clip),mean_display_gray_range=[min(gray),max(gray)],identical_gray_frames=duplicates,
        review_frames=[dict(frame=i,delta=round(v,6)) for v,i in sorted(change,reverse=True)[:8]]),indent=2)

if __name__=="__main__":
    if len(sys.argv)!=6:
        raise SystemExit("Usage: check_clip.py FFMPEG_BIN_DIR VIDEO FPS EXPECTED_FRAMES CUT_STARTS")
    exe,path,fps,frames,starts=sys.argv[1:]
    print(scan(Path(exe).resolve(),Path(path).resolve(),Fraction(fps),int(frames),{int(x) for x in starts.split(",")}))
