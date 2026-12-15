"""Assemble verified three-view reviews. Output frame IDs are global and zero-based."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_reviews import label, read_side, probe_video
from review_capture import INDEX, KEYS, command, fingerprint, load, local, tool

# Geometry in the review sheet, not dimensions of any character.
W, H, SIZE, CROP = 1728, 972, 816, 396
PANEL = (("eyeBlinkLeft","左眨眼"), ("eyeBlinkRight","右眨眼"),
         ("mouthSmileLeft","左笑"), ("mouthSmileRight","右笑"),
         ("cheekPuff","鼓腮"), ("jawOpen","张颌"), ("mouthClose","闭唇"), ("tongueOut","吐舌"))
COLORS = ("7BE5CC", "7BE5CC", "BEB6FF", "BEB6FF", "FFC18B", "91D4FF", "91D4FF", "FFACC8")
KIND = {"test":"TEST  人工测试", "unknown":"来源未确认", "recorded":"实录"}
BASE = "121C2B"


def stamp(i):
    return f"{i//3600}:{i//60%60:02d}:{i%60:02d}.00"


def display(i, fps):
    ms = round(i*1000/fps)
    return f"{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}"


def color(rgb):
    return r"\1c&H"+rgb[4:]+rgb[2:4]+rgb[:2]+"&"


def pos(x,y):
    return fr"\pos({x},{y})"


def box(x,y,w,h):
    return f"m {x} {y} l {x+w} {y} {x+w} {y+h} {x} {y+h}"


def overlay(file,group,total,settings):
    rows, fps = group.rows, group.fps
    base, limit = group.base, len(rows)
    if not 0 < limit < 36000:
        raise ValueError("每段需 1 至 35999 帧，请按时间窗分段")
    with file.open("x", encoding="utf8") as dst:
        dst.write(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: CN,Microsoft YaHei,26,&H00F1F5FF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1
Style: Num,Consolas,29,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
""")

        def draw(text,x,y,size=26,rgb="EDF4FD",font="CN",i=None,extra="",layer=2):
            a,b = (0,limit) if i is None else (i,i+1)
            hint = "{"+pos(x,y)+fr"\fs{size}"+color(rgb)+extra+"}"
            dst.write(f"Dialogue: {layer},{stamp(a)},{stamp(b)},{font},,0,0,0,,{hint}{text}\n")

        def rect(paths,rgb,i=None,layer=0):
            if paths:
                draw(" ".join(paths),0,0,1,rgb,i=i,extra=r"\an7\p1",layer=layer)

        draw(settings.title,32,34,30,"F3F6FF",extra=r"\b1")
        draw(f"{group.index:02d} / {total:02d}",442,35,27,"86E7D6","Num")
        draw(group.title,558,34,28)
        heading = KIND[group.q["kind"]]
        if group.q["inferred_clock"]:
            heading += "  推算时间"
        draw(heading,880,34,25,"8AE7D4" if heading=="实录" else "FFBC85")
        draw(f"{group.sides[1]['yaw']:g}°  眉眼与唇齿",1103,34,23,"B5C5DC")
        # Same channels for every clip. No rank sorting while the face moves.
        rect([box(32+212*j,944,178,5) for j in range(len(PANEL))],"334359")
        for j,(_,name) in enumerate(PANEL):
            draw(name,32+212*j,917,25,"CED9EB")
        for i,row in enumerate(rows):
            n = base+i
            draw(f"F{n:06d}   {display(n,fps)}",1696,34,29,"FFFFFF","Num",i,r"\an6")
            flags = set(row["status"].split("+"))-{"OK","PAIR"}
            if flags:
                draw("+".join(sorted(flags)),1090,34,19,"FFD296","Num",i,r"\an6")
            for j,(k,_) in enumerate(PANEL):
                x = 32+212*j
                val = float(row[k])
                c = "FFD191" if k=="mouthClose" and "PAIR" in row["status"] else COLORS[j]
                draw(f"{val:.2f}",x+178,917,30,c,"Num",i,r"\an6")
                width = round(val*178)
                if width:
                    rect([box(x,944,width,5)],c,i,1)


def signature(docs):
    return [{k:doc.get(k) for k in ("camera","focus","yaw","projection","render_size","samples",
                                   "blender","denoise","compute","crf")} for doc in docs]


def load_group(item,index,base,probe):
    title, prep, *sources = item
    title,prep = label(title), local(prep)
    sources = [local(path) for path in sources]
    q,rows = load(SimpleNamespace(prepared=prep))
    for name,digest in (("samples.csv","samples_sha256"),("raw.jsonl","raw_sha256")):
        if q.get(digest) and fingerprint(prep/name)!=q[digest]:
            raise ValueError(f"预处理文件 {name} 已与采样记录不符")
    if q["preview"].get("row_window"):
        raise ValueError("逐行检查不代表原始速度，请单独播放")
    fps = Fraction(q["preview"]["fps"])
    docs = [read_side(p,q,rows,fps,probe) for p in sources]
    if len({doc["model_sha256"] for doc in docs})!=1:
        raise ValueError("三个视图需要完全相同的模型")
    if [v["focus"] for v in docs] != ["face","eyes","mouth"]:
        raise ValueError("三个视图顺序须为整脸、眉眼、唇齿")
    if docs[1]["yaw"]!=docs[2]["yaw"] or docs[0]["yaw"]!=0:
        raise ValueError("需要正脸和两个角度相同的局部视图")
    for d,rh in zip(docs,[SIZE,CROP,CROP]):
        w,h = d["render_size"]
        v = d["video"]
        if w<400 or (v["width"],v["height"]) != (w,h+54) or abs(h/w-rh/SIZE)>.003:
            raise ValueError("建议整脸用 816×816，局部用 816×396。不要先裁掉校验字幕")
    return SimpleNamespace(index=index,base=base,title=title,q=q,rows=rows,fps=fps,sides=docs,
                           sources=sources,model=docs[0]["model_sha256"])


def metadata_text(value):
    return re.sub(r"([=;#\\])",r"\\\1",value)


def encode_one(work,g,total,a,ff):
    dest = f"p{g.index:04d}"
    overlay(work/(dest+".ass"),g,total,a)
    ins,filters = [],[]
    for j,(src,doc) in enumerate(zip(g.sources,g.sides)):
        ins.extend(["-protocol_whitelist","file","-threads","2","-i",str((src/"review.mp4").resolve())])
        w,h = doc["render_size"]
        target = SIZE if j==0 else CROP
        filters.append(f"[{j}:v]crop={w}:{h}:0:0,scale={SIZE}:{target}:flags=lanczos,setsar=1,"
                       f"settb=expr=1/1000,setpts=N*1000[p{j}]")
    fps = g.fps
    filters.extend([f"[p0][p1][p2]xstack=inputs=3:layout=0_0|848_0|848_420:fill=0x{BASE},"
                    f"pad={W}:{H}:32:70:color=0x{BASE},setsar=1,ass={dest}.ass,"
                    f"settb=expr={fps.denominator}/{fps.numerator},setpts=N[out]"])
    command([ff,"-v","error","-nostdin","-n","-filter_complex_threads","3",*ins,
             "-filter_complex",";".join(filters),"-map","[out]","-an","-threads","5","-c:v","libx264",
             "-crf","14","-preset","veryfast","-g",str(max(1,round(float(fps)))),"-bf","0",
             "-r",str(fps),"-pix_fmt","yuv420p","-video_track_timescale",str(fps.numerator*1000),
             dest+".mp4"],work)
    return dest+".mp4"


def assemble(a):
    if os.path.lexists(a.out):
        raise FileExistsError(a.out)
    ff,probe = tool(a,"ffmpeg"),tool(a,"ffprobe")
    total = len(a.clip)
    groups,base = [],0
    for i,entry in enumerate(a.clip,1):
        g = load_group(entry,i,base,probe)
        if groups:
            first = groups[0]
            if first.model!=g.model or first.fps!=g.fps or first.q["kind"]!=g.q["kind"]:
                raise ValueError("禁止混合不同版本的模型、帧率或来源类别")
            if signature(first.sides)!=signature(g.sides):
                raise ValueError("不同段的相机、画幅或采样设置不一致")
        groups.append(g)
        base += len(g.rows)
    fps = groups[0].fps
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        work = Path(tmp)
        final = work/"final"
        final.mkdir()
        video, index = final/"review.mp4", final/"index.csv"
        metadata = [";FFMETADATA1", "title="+metadata_text(a.title)]
        reports,playlist = [],[]
        with index.open("x",encoding="utf-8-sig",newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["global_frame0","video_s","take1","kind",*INDEX,*KEYS])
            for g in groups:
                print("CLIP",g.index,g.title,len(g.rows),flush=True)
                for j,row in enumerate(g.rows):
                    i = g.base+j
                    writer.writerow([i,float(i/fps),g.index,g.q["kind"],*(row[k] for k in INDEX+list(KEYS))])
                end = g.base+len(g.rows)
                metadata += ["[CHAPTER]",f"TIMEBASE={fps.denominator}/{fps.numerator}",
                             f"START={g.base}",f"END={end}",f"title={g.index:02d} "+metadata_text(g.title)]
                reports.append(dict(take1=g.index,title=g.title,frame0=g.base,end_exclusive=end,
                                     source_file=Path(g.q["source"]).name,source_sha256=g.q["sha256"],
                                     timeline_sha256=g.q["preview"]["sha256"],device=g.q.get("device"),
                                     samples_sha256=g.q.get("samples_sha256"),raw_sha256=g.q.get("raw_sha256"),
                                     software=g.q.get("software"),rows=g.q["rows"],preview=g.q["preview"],
                                     status=dict(Counter(r["status"] for r in g.rows)),
                                     views=[v["video_sha256"] for v in g.sides]))
                name = encode_one(work,g,total,a,ff)
                playlist += [f"file '{name}'",f"duration {float(len(g.rows)/fps):.9f}"]
        (work/"chapters.txt").write_text("\n".join(metadata)+"\n",encoding="utf8")
        (work/"list.txt").write_text("\n".join(playlist)+"\n",encoding="utf8")
        command([ff,"-v","error","-nostdin","-n","-protocol_whitelist","file","-f","concat","-safe","1",
                 "-i","list.txt","-f","ffmetadata","-i","chapters.txt","-map","0:v:0","-map_metadata","1",
                 "-map_chapters","1","-c:v","copy","-movflags","+faststart","final/review.mp4"],work)
        actual = probe_video(probe,video)
        if (int(actual["nb_read_frames"])!=base or Fraction(actual["avg_frame_rate"])!=fps or
            [actual["width"],actual["height"]] != [W,H]):
            raise ValueError(f"合成后视频数据有误 {actual}")
        pts = json.loads(command([probe,"-v","error","-protocol_whitelist","file","-select_streams","v:0",
                                  "-show_entries","packet=pts_time:chapter=start_time,end_time","-of","json",
                                  "final/review.mp4"],work))
        if (len(pts["packets"])!=base or
            any(abs(float(p["pts_time"])-float(i/fps))>1.e-5 for i,p in enumerate(pts["packets"]))):
            raise ValueError("合成时间戳漂移")
        if (len(pts.get("chapters",[]))!=total or
            any(abs(float(chap["start_time"])-float(g.base/fps))>.0011 or
                abs(float(chap["end_time"])-float((g.base+len(g.rows))/fps))>.0011
                for g,chap in zip(groups,pts["chapters"]))):
            raise ValueError("章节时间错误")
        doc = dict(schema="ho.face.sequence/1",kind=groups[0].q["kind"],title=a.title,
                   model=groups[0].sides[0]["model"],model_sha256=groups[0].model,
                   cameras=signature(groups[0].sides),panels=PANEL,takes=reports,
                   frames=base,fps=str(fps),video=actual,video_sha256=fingerprint(video),
                   index_sha256=fingerprint(index))
        (final/"sequence.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf8")
        if os.path.lexists(a.out):
            raise FileExistsError(a.out)
        final.rename(a.out)
    print("SEQUENCE OK",base,fps,a.out,flush=True)


if __name__=="__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=local,help="新目录。写入 review.mp4、index.csv 和 sequence.json")
    ap.add_argument("--title",type=label,default="面捕复查")
    ap.add_argument("--clip",nargs=5,required=True,action="append",
                    metavar=("LABEL","PREPARED","FRONT","EYES","MOUTH"),
                    help="每段一组标题和四个目录。顺序即播放顺序")
    ap.add_argument("--ffmpeg-dir",type=local)
    assemble(ap.parse_args())
