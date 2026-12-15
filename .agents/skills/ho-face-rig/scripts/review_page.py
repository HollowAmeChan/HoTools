"""Build a local, single-file review UI next to a verified three-view video."""
import argparse
import base64
import csv
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare_reviews import label,read_side
from review_capture import INDEX,KEYS,fingerprint,load,local,tool


def require(cond,msg):
    if not cond:
        raise ValueError(msg)


def seconds(v):
    if v=="":
        return None
    f=float(v)
    if not math.isfinite(f):
        raise ValueError("时间和通道必须是有限数")
    return f


def get_profiles(folder, manifest, rows, marks, args):
    """Only allow already verified, frame-identical angles of this version."""
    from profile_cases import YAW,row_hash
    from compare_reviews import probe_video
    source=json.loads((folder/"profiles.json").read_text(encoding="utf8"))
    require(source.get("schema")=="ho.face.profiles/1" and source["kind"]==manifest["kind"] and
            source["model_sha256"]==manifest["model_sha256"] and source["fps"]==manifest["fps"],
            "补充机位与主片版本不符")
    require(source["yaw"]==list(YAW) and source["clips"],"转面角度不符或无样本")
    keys=("source_sha256","timeline_sha256","frame0","end_exclusive")
    expected=[{k:t[k] for k in keys} for t in manifest["takes"]]
    require(source["takes"]==expected,"转面机位章节或采样与主片不符")
    probe=tool(args,"ffprobe")
    clips=[]
    size=0
    seen=set()
    labels={i:label for i,label,channel in marks}
    for c in source["clips"]:
        i,lo,hi=int(c["center"]),int(c["frame0"]),int(c["end_exclusive"])
        require(i in labels and i not in seen and any(
                t["frame0"]<=lo<=i<hi<=t["end_exclusive"] for t in expected),
                "请为每个转面中心设置唯一 --jump，检查章节边界")
        require(len(rows[lo:hi])==hi-lo and row_hash(rows[lo:hi])==c["rows_sha256"],
                "转面输入与主片逐帧记录不符")
        path=folder/f"F{i:06d}.mp4"
        size+=path.stat().st_size
        require(size<=32*1024*1024 and fingerprint(path)==c["video_sha256"],
                "转面片段有变化或合计超过 32 MiB，请选更短窗口")
        actual=probe_video(probe,path)
        require(int(actual["nb_read_frames"])==hi-lo and Fraction(actual["avg_frame_rate"])==Fraction(source["fps"]) and
                (actual["width"],actual["height"])==(source["size"]*3,source["size"]),
                "转面视频帧数、速率或尺寸不符")
        seen.add(i)
        clips.append(dict(center=i,name=labels[i],start=lo,end=hi,data=base64.b64encode(path.read_bytes()).decode("ascii")))
    return sorted(clips,key=lambda x:x["center"])


def build(a):
    dest=a.sequence/"review.html"
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    data=json.loads((a.sequence/"sequence.json").read_text(encoding="utf8"))
    require(data["schema"]=="ho.face.sequence/1","版本不符")
    require(fingerprint(a.sequence/"review.mp4")==data["video_sha256"] and
            fingerprint(a.sequence/"index.csv")==data["index_sha256"],"请使用原始合成视频和索引")
    require(len(a.prepared)==len(data["takes"]),"预处理目录数量与视频章节数不符")
    movie_rows=[]
    model=dict(title=data["title"],fps=float(Fraction(data["fps"])),kind=data["kind"],
               keys=KEYS,frames=[],takes=[],marks=[],detail=None)
    with (a.sequence/"index.csv").open(encoding="utf-8-sig",newline="") as stream:
        idx=csv.DictReader(stream)
        for n,(prep,take) in enumerate(zip(a.prepared,data["takes"])):
            q,rows=load(SimpleNamespace(prepared=prep))
            require(q["sha256"]==take["source_sha256"] and
                    q["preview"]["sha256"]==take["timeline_sha256"] and q["kind"]==data["kind"],
                    f"第 {n+1} 段源数据或时间序列不符")
            require(not take.get("samples_sha256") or q.get("samples_sha256")==take["samples_sha256"],
                    "原始行与合成报告不符")
            if a.profiles:
                movie_rows.extend(rows)
            path=prep/"samples.csv"
            require(q.get("samples_sha256")==fingerprint(path),"逐行表校验失败，需用当前版本重新整理")
            samples=[]
            with path.open(encoding="utf8",newline="") as fp:
                for i,row in enumerate(csv.DictReader(fp)):
                    require(int(row["row0"])==i,"原始行号顺序有误")
                    samples.append([seconds(row["elapsed_s"]),seconds(row["source_s"]),
                                    *[seconds(row[k]) for k in KEYS]])
            require(len(samples)==take["rows"] and len(model["frames"])==take["frame0"],
                    "原始行数或章节起点有误")
            for row in rows:
                saved=next(idx,None)
                require(saved and int(saved["global_frame0"])==len(model["frames"]) and
                        int(saved["take1"])==n+1 and saved["kind"]==q["kind"] and
                        all(row[k]==saved[k] for k in INDEX+list(KEYS)), "视频帧与采样行无法对齐")
                i=int(row["row0"])
                src=samples[i]
                count=int(row["used"])
                require(abs(src[0]-float(row["sample_elapsed_s"]))<1.e-6 and
                        abs(src[1]-float(row["source_s"]))<1.e-6,"源时间与索引不符")
                for k,v in zip(KEYS,src[2:]):
                    eff=max(0.,min(v or 0.,1.)) if count else 0.
                    require(abs(eff-float(row[k]))<1.e-8,"逐行数值与复查输入不一致")
                model["frames"].append([n,i,float(row["elapsed_s"]),row["status"],count])
            require(len(model["frames"])==take["end_exclusive"],"章节结束帧不符")
            model["takes"].append(dict(name=take["title"],file=take["source_file"],start=take["frame0"],
                                       end=take["end_exclusive"],samples=samples))
        require(next(idx,None) is None and len(model["frames"])==data["frames"],"帧表长度有误")
    for number,title in a.jump:
        i=int(number)
        require(0<=i<data["frames"],"跳转标记超出范围")
        text,sep,channel=title.partition("|")
        require(not sep or channel in KEYS,"标记通道不在标准表内")
        model["marks"].append([i,label(text),channel])
    model["marks"].sort(key=lambda x:x[0])
    if a.profiles:
        model["profiles"]=get_profiles(a.profiles,data,movie_rows,model["marks"],a)
    require(a.detail or not a.detail_key, "--detail-key 需与 --detail 一起指定")
    if a.detail:
        number,prep,render=a.detail
        n=int(number)-1
        require(0<=n<len(a.prepared),"逐行窗口的章节号超出范围")
        q,rows=load(SimpleNamespace(prepared=local(prep)))
        win=q["preview"].get("row_window")
        require(win and q["sha256"]==data["takes"][n]["source_sha256"] and
                q["kind"]==data["kind"] and q.get("samples_sha256")==fingerprint(a.prepared[n]/"samples.csv"),
                "逐行窗口应来自该段的同一份原始记录")
        doc=read_side(local(render),q,rows,Fraction(q["preview"]["fps"]),tool(a,"ffprobe"))
        require(doc["model_sha256"]==data["model_sha256"],"逐行回放与主片的模型不同")
        path=local(render)/"review.mp4"
        require(path.stat().st_size<16777216,"请把逐行演示缩短到 16 MiB 内")
        origin=win[0]
        require(len(rows)==win[1]-origin and all(int(r["row0"])==origin+j for j,r in enumerate(rows)),
                "逐行回放有跳帧")
        window=model["takes"][n]["samples"][origin:win[1]]
        require(len(window)==len(rows),"逐行窗口超出原始记录范围")
        for sample,row in zip(window,rows):
            require(abs(sample[0]-float(row["sample_elapsed_s"]))<1.e-6 and
                    abs(sample[1]-float(row["source_s"]))<1.e-6,"逐行片的原始时间不一致")
            used=int(row["used"])
            for channel,val in zip(KEYS,sample[2:]):
                eff=max(0.,min(val or 0.,1.)) if used else 0.
                require(abs(eff-float(row[channel]))<1.e-8,"逐行片实测值与原始行不一致")
        point=None
        if a.detail_key:
            valid=[i for i,row in enumerate(rows) if int(row["used"]) and
                   window[i][2+KEYS.index(a.detail_key)] is not None]
            require(valid,"逐行窗口没有指定通道的有效值")
            point=max(valid,key=lambda i:float(rows[i][a.detail_key]))
        model["detail"]=dict(take=n,first=origin,count=len(rows),fps=float(Fraction(q["preview"]["fps"])),
                             channel=a.detail_key,peak=point,status=[r["status"] for r in rows],
                             data=base64.b64encode(path.read_bytes()).decode("ascii"))
    # No file-system locations, raw camera metadata, database or network requests.
    html=(Path(__file__).resolve().parent.parent/"assets"/"review.html").read_text(encoding="utf8")
    require(html.count("@@DATA@@")==1,"页面模板无效")
    payload=json.dumps(model,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    payload=payload.replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e")
    with dest.open("x",encoding="utf8") as stream:
        stream.write(html.replace("@@DATA@@",payload))
    print("PAGE OK",len(model["frames"]),"frames",sum(len(t["samples"]) for t in model["takes"]),"rows",dest)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sequence",type=local)
    ap.add_argument("--prepared",type=local,action="append",required=True,help="依次指定每段预处理目录")
    ap.add_argument("--jump",nargs=2,action="append",default=[],metavar=("GLOBAL_FRAME0","LABEL"))
    ap.add_argument("--detail",nargs=3,metavar=("TAKE1","PREPARED","RENDERED"),help="可选的单段逐行复查短窗")
    ap.add_argument("--detail-key",choices=KEYS,help="逐行窗口的重点参数，标出窗口内最高驱动值")
    ap.add_argument("--profiles",type=local,help="同主片时序的可选补充角度短片目录")
    ap.add_argument("--ffmpeg-dir",type=local)
    build(ap.parse_args())
