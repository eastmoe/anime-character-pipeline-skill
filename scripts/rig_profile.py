"""Inspect a scene rig and propose only verified A63 name and parent matches."""
from __future__ import annotations
import json
import sys
import unicodedata
from pathlib import Path
import bpy

args:list[str]=sys.argv[sys.argv.index("--")+1:]
if len(args) not in (1,2) or not all(a.strip() for a in args):
    raise ValueError("Expected -- OUTPUT_DIRECTORY [ARMATURE_NAME]")
P:Path=Path(args[0]).resolve()
rigs:list[bpy.types.Object]=[o for o in bpy.context.scene.objects if o.type=="ARMATURE" and (len(args)==1 or o.name==args[1])]
if len(rigs)!=1:
    raise ValueError(f"Expected one armature, found {[r.name for r in rigs]}")
rig:bpy.types.Object=rigs[0]

def inventory()->list[tuple[str,str,str,str]]:
    body:list[tuple[str,str,str,str]]=[
        ("全ての親","root","","check_root"),
        ("下半身","pelvis","root","solve_parent"),
        ("上半身","spine","pelvis","solve_parent"),
        ("上半身2","chest","spine","check_split"),
        ("首","neck","chest","fk"),
        ("頭","head","neck","fk")]
    limb:list[tuple[str,str,str,str]]=[
        ("肩","clavicle","chest","fk"),("腕","upper_arm","clavicle","fk"),
        ("ひじ","forearm","upper_arm","fk"),("手首","hand","forearm","fk"),
        ("足","thigh","pelvis","leg_fk"),("ひざ","shin","thigh","leg_fk"),
        ("足首","foot","shin","leg_fk")]
    for side,letter in (("左",".L"),("右",".R")):
        body.extend((side+j,name+letter,parent if parent in ("pelvis","chest") else parent+letter,mode) for j,name,parent,mode in limb)
        for finger,jp in (("index","人指"),("middle","中指"),("ring","薬指"),("pinky","小指"),("thumb","親指")):
            for n in range(1,4):
                digit:str="０１２３"[n-1 if finger=="thumb" else n]
                parent:str="hand" if n==1 else f"{finger}.{n-1:02}"
                body.append((side+jp+digit,f"{finger}.{n:02}{letter}",parent+letter,"check_thumb" if finger=="thumb" else "finger"))
    return body

def detail(b:bpy.types.Bone)->dict[str,str|float|bool|list[float]|list[list[float]]]:
    return dict(name=b.name,parent=b.parent.name if b.parent else "",deform=b.use_deform,
                length=b.length,head=list(b.head_local),tail=list(b.tail_local),
                matrix=[list(row) for row in b.matrix_local])

bones:bpy.types.ArmatureBones=rig.data.bones

def ik_ancestry(obj:bpy.types.Object)->dict[str,object]:
    labels:dict[str,list[str]]={}
    for pb in obj.pose.bones:
        jp:str=getattr(getattr(pb,"mmd_bone",None),"name_j","")
        for raw in {pb.name,jp} - {""}:
            label:str=unicodedata.normalize("NFKC",raw)
            if pb.name not in labels.setdefault(label,[]):
                labels[label].append(pb.name)
    global_bones:list[str]=labels.get("全ての親",[])
    targets:set[str]={c.subtarget for pb in obj.pose.bones for c in pb.constraints
                      if c.type=="IK" and c.target==obj and c.subtarget}
    feet:dict[str,list[str]]={side+part:labels.get(side+part,[]) for side in ("左","右")
                            for part in ("足IK","つま先IK")}
    targets.update(name for hits in feet.values() for name in hits)
    paths:dict[str,list[str]]={name:[name]+[b.name for b in obj.data.bones[name].parent_recursive]
                               for name in sorted(targets) if name in obj.data.bones}
    outside:list[str]|None=([n for n,path in paths.items() if global_bones[0] not in path]
                             if len(global_bones)==1 else None)
    return dict(all_parent_candidates=global_bones,foot_candidates=feet,target_to_root=paths,
                missing_ik_targets=sorted(targets-set(paths)),outside_all_parent=outside)

rows:list[dict[str,str]]=[dict(jp=jp,target=name,role=role) for jp,name,parent,role in inventory()
    if name in bones and (bones[name].parent.name if bones[name].parent else "")==parent]
targets:set[str]={row["target"] for row in rows}
if len(rows)!=len(targets) or len(rows)!=len({row["jp"] for row in rows}):
    raise ValueError("Ambiguous direct mapping")
def link(o:bpy.types.Object)->str:
    if any(m.type=="ARMATURE" and m.object==rig for m in o.modifiers):
        return "armature_modifier"
    parent:bpy.types.Object|None=o.parent
    while parent is not None and parent!=rig:
        parent=parent.parent
    if parent!=rig:
        return ""
    return "direct_parent" if o.parent==rig else "ancestor"

skin:list[bpy.types.Object]=[o for o in bpy.context.scene.objects if o.type=="MESH" and link(o)]
props=dict(armature=rig.name,bones=[detail(b) for b in bones],unmapped=sorted(set(bones.keys())-targets),
           ik_ancestry=ik_ancestry(rig),
           mesh_links={o.name:link(o) for o in skin},constraint_types={b.name:[c.type for c in b.constraints] for b in rig.pose.bones if b.constraints},
           constraints=sum(len(b.constraints) for b in rig.pose.bones),candidates=len(rows),
           matrix_world=[list(row) for row in rig.matrix_world],unit_scale=bpy.context.scene.unit_settings.scale_length,
           morph_names=sorted({b.name for o in skin if o.data.shape_keys for b in o.data.shape_keys.key_blocks}))
P.mkdir(parents=True,exist_ok=True)
for name in ("rig.json","candidates.json"):
    if (P/name).exists():
        raise FileExistsError(P/name)
(P/"rig.json").write_text(json.dumps(props,ensure_ascii=False,indent=2),encoding="utf8")
(P/"candidates.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
print(rig.name,len(bones),len(rows),props["unmapped"],props["constraints"])
