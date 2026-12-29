"""Read VMD 0002 track names, section lengths and optional rig candidates."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import json
import math
import struct
import sys
import unicodedata

BoneKey=tuple[int,tuple[float,...],tuple[float,...]]
POSITION_EPS:float=1e-5
ANGLE_EPS_DEG:float=1e-3

def shortest_angle(a:tuple[float,...],b:tuple[float,...])->float:
    # Unit quaternions q and -q encode the same rotation.
    d:float=math.dist(a,b)
    s:float=math.dist(a,tuple(-x for x in b))
    return math.degrees(4*math.atan2(min(d,s),max(d,s)))

def measure_keys(keys:list[BoneKey])->dict[str,float|str]:
    frame,origin,base=min(keys,key=lambda k:k[0])
    translation:float=max(math.dist(p,origin) for _,p,_ in keys)
    rotation:float=max(shortest_angle(q,base) for _,_,q in keys)
    start_shift:float=math.hypot(*origin)
    start_angle:float=shortest_angle(base,(0.,0.,0.,1.))
    state:str="near_identity"
    if translation>POSITION_EPS or rotation>ANGLE_EPS_DEG:
        state="varying"
    elif start_shift>POSITION_EPS or start_angle>ANGLE_EPS_DEG:
        state="constant_offset"
    return dict(state=state,first_frame=frame,first_shift=start_shift,first_angle_deg=start_angle,
                max_shift_from_first=translation,max_angle_from_first_deg=rotation)

def field(data:bytes,start:int,size:int,label:str)->bytes:
    if start+size>len(data):
        raise ValueError(f"{label} at byte {start}: expected {size} bytes, found {len(data)-start}")
    return data[start:start+size]

def decoded(data:bytes,pos:int)->str:
    raw:bytes=data.partition(b"\0")[0]
    if not raw:
        raise ValueError(f"Missing or invalid name at byte {pos}")
    return raw.decode("cp932",errors="strict")

def canonical(name:str)->str:
    return unicodedata.normalize("NFKC",name).casefold()

def profile(path:Path)->dict[str,str]:
    rows:object=json.loads(path.read_text(encoding="utf8"))
    if not isinstance(rows,list):
        raise ValueError("Expected an array of mapping rows")
    pairs:dict[str,str]={}
    for row in rows:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ("jp","target")):
            raise ValueError(f"Invalid mapping row: {row!r}")
        jp:str=row["jp"]
        target:str=row["target"]
        key:str=canonical(jp)
        if len(jp.encode("cp932"))>15 or key in pairs or target in pairs.values():
            raise ValueError(f"Unrepresentable name or non-unique direct mapping: {jp} -> {target}")
        pairs[key]=target
    return pairs

def inspect(path:Path,pairs:dict[str,str])->str:
    data:bytes=path.read_bytes()
    if not field(data,0,50,"header").startswith(b"Vocaloid Motion Data 0002"):
        raise ValueError(f"Expected VMD 0002 in {path}")
    pos:int=50
    counts:dict[str,int]={}
    names:dict[str,Counter[str]]={k:Counter() for k in ("bones","morphs","ik")}
    max_frame:int=0
    seen:set[tuple[str,str,int]]=set()
    duplicates:int=0
    first:dict[str,bytes]={}
    moving:set[str]=set()
    bone_keys:dict[str,list[BoneKey]]={}
    switching:dict[str,list[tuple[int,int]]]={}
    warnings:list[str]=[]
    for label,width in (("bones",111),("morphs",23),("camera",61),("light",28),("shadow",9),("display_ik",9)):
        if pos==len(data) and label not in ("bones","morphs"):
            break
        count:int=int.from_bytes(field(data,pos,4,label),"little")
        pos+=4
        counts[label]=count
        for _ in range(count):
            block:bytes=field(data,pos,width,label)
            named:bool=label in names
            name:str=decoded(block[:15],pos) if named else ""
            frame:int=struct.unpack_from("<I",block,15 if named else 0)[0]
            max_frame=max(max_frame,frame)
            token:tuple[str,str,int]=(label,name,frame)
            duplicates+=int(token in seen)
            seen.add(token)
            if named:
                names[label][name]+=1
                payload:bytes=block[19:47] if label=="bones" else block[19:23]
                channel:str=label+"/"+name
                if payload!=first.setdefault(channel,payload):
                    moving.add(channel)
                values:tuple[float,...]=struct.unpack("<7f" if label=="bones" else "<f",payload)
                if not all(map(math.isfinite,values)):
                    raise ValueError(f"Non-finite key in {channel} at frame {frame}, offset {pos}")
                if label=="bones":
                    norm:float=math.hypot(*values[3:])
                    if norm<1e-8:
                        raise ValueError(f"Zero rotation in {channel} at frame {frame}, offset {pos}")
                    if abs(norm-1.0)>.005:
                        warnings.append(f"Quaternion length {norm:.5g} in {channel} at frame {frame}")
                    bone_keys.setdefault(name,[]).append((frame,values[:3],tuple(x/norm for x in values[3:])))
            pos+=width
            if label=="display_ik":
                for _ in range(int.from_bytes(block[5:],"little")):
                    entry:bytes=field(data,pos,21,"IK entry")
                    full:str=decoded(entry[:20],pos)
                    if len(full.encode("cp932"))>15:
                        warnings.append(f"IK name exceeds mmd_tools 4.5.14 read width at {pos}: {full}")
                    if entry[20] not in (0,1):
                        raise ValueError(f"Invalid IK state for {full} at byte {pos+20}")
                    switching.setdefault(full,[]).append((frame,entry[20]))
                    duplicates+=int(("ik",full,frame) in seen)
                    seen.add(("ik",full,frame))
                    names["ik"][full]+=1
                    pos+=21
    if pos!=len(data):
        raise ValueError(f"Unparsed data from byte {pos}, file length {len(data)}")
    used:set[str]=set(names["bones"])|set(names["ik"])
    mapping:dict[str,str|None]={s:pairs.get(canonical(s)) for s in sorted(used)}
    collisions:list[str]=[name for name,n in Counter(x for x in mapping.values() if x).items() if n>1]
    activity:dict[str,dict[str,float|str]]={n:measure_keys(k) for n,k in sorted(bone_keys.items())}
    return json.dumps(dict(file=path.name,bytes=pos,sections=counts,tracks=names,max_frame=max_frame,
        duplicate_keys=duplicates,bone_or_ik_candidates=mapping,candidate_collisions=collisions,
        bone_activity=activity,activity_thresholds=dict(vmd_units=POSITION_EPS,degrees=ANGLE_EPS_DEG),
        changed_payloads=sorted(moving),ik_states=switching,warnings=warnings),ensure_ascii=False,indent=2)

if __name__=="__main__":
    if len(sys.argv) not in (2,3):
        raise SystemExit("Usage: inspect_vmd.py motion.vmd [profile.json]")
    print(inspect(Path(sys.argv[1]),profile(Path(sys.argv[2])) if len(sys.argv)==3 else {}))
