"""Local, read-only batch tests of evaluated mouth meshes in millimetres.

Blender background required for its BVH implementation. The interchange
contains only numeric arrays and fixed-width unicode. No live driver calls.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

VERSION = "ho.face.oral/1"
ZONES = ("skin", "rim", "wall", "upper", "lower", "tongue")
CONTACTS = (("upper", "skin"), ("lower","skin"), ("upper","rim"), ("lower","rim"),
            ("tongue","skin"), ("tongue","rim"), ("upper","tongue"),
            ("lower","tongue"), ("upper","lower"),
            ("wall","skin"), ("rim","skin"))


def require(value, why):
    if not value:
        raise ValueError(why)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for buf in iter(lambda: f.read(1024*1024), b""):
            h.update(buf)
    return h.hexdigest()


def directions(yaws, pitches):
    out = {}
    for y in yaws:
        for p in pitches:
            require(math.isfinite(y) and math.isfinite(p) and abs(y) <= 180 and abs(p) < 90, "invalid view")
            a, b = math.radians(y), math.radians(p)
            out[f"{y:g}/{p:g}"] = np.array((math.sin(a)*math.cos(b),
                                             -math.cos(a)*math.cos(b),math.sin(b)))
    require(out, "missing views")
    return out


def index_rows(a, width, n, name):
    g = np.asarray(a)
    require(g.ndim==2 and g.shape[1]==width and len(g)>0 and g.dtype.kind in "iu", name+" topology")
    require(0 <= g.min() and g.max() < n, name+" bounds")
    require(np.all(np.diff(np.sort(g,axis=1),axis=1)>0), name+" repeated vertices")
    return g.astype(np.int32)


class OralGuard:
    def __init__(self, basis, triangles, margins, yaws=(0,-25,25,-42,42,-65,65,-90,90),
                 pitches=(0,), divisions=5, bias=.012, self_zones=()):
        from mathutils.bvhtree import BVHTree
        self.make = BVHTree.FromPolygons
        self.shape = np.asarray(basis).shape
        n = self.shape[0]
        require(self.shape == (n,3) and n and np.isfinite(basis).all(), "invalid basis")
        self.tri = {}
        self.local = {}
        for name in ZONES:
            t = self.tri[name] = index_rows(triangles[name],3,n,name)
            verts, loc = np.unique(t, return_inverse=True)
            self.local[name]=(verts,loc.reshape(-1,3).tolist())
        self.all = np.concatenate(list(self.tri.values())).tolist()
        self.views = directions(yaws,pitches)
        self.edges = {}
        for name in ("upper","lower"):
            edge = index_rows(margins[name],2,n,name+" roots")
            mesh = set(tuple(sorted((i,j)))for t in self.tri[name] for i,j in zip(t, np.roll(t,-1)))
            pairs=[tuple(sorted(e)) for e in edge]
            require(len(set(pairs))==len(pairs) and set(pairs)<=mesh,name+" root margin must be unique real edges")
            self.edges[name] = edge
        require(1 <= divisions <= 64 and 0 < bias < 1., "invalid root sampling")
        self.frac = ((np.arange(divisions)+.5)/divisions)[None,:,None]
        self.bias = bias
        self.self_zones = tuple(dict.fromkeys(self_zones))
        require(set(self.self_zones) <= set(ZONES), 'unknown self test zone')

    def scan(self, verts, contacts=True, roots=True):
        p = np.ascontiguousarray(verts,dtype=np.float64)
        require(p.shape==self.shape and np.isfinite(p).all(),"invalid evaluated geometry")
        result = {"contacts":{}, "roots":{}}
        if contacts:
            trees = {}
            def tree(n):
                if n not in trees:
                    i,t=self.local[n]
                    trees[n]=self.make(p[i].tolist(),t,all_triangles=True)
                return trees[n]
            for a,b in CONTACTS + tuple((z,z) for z in self.self_zones):
                hit=tree(a).overlap(tree(b))
                if a == b:
                    hit=[(i,j) for i,j in hit if i < j]
                if hit:
                    # Never count triangles sharing authored seam vertices.
                    hit=[(i,j) for i,j in hit if set(self.tri[a][i]).isdisjoint(self.tri[b][j])]
                    if hit:
                        i,j=hit[0]
                        result["contacts"][a+"/"+b]={"count":len(hit),
                            "sample":[self.tri[a][i].tolist(),self.tri[b][j].tolist()]}
        if roots:
            tree=self.make(p.tolist(),self.all,all_triangles=True)
            for name,edge in self.edges.items():
                start=p[edge[:,0]]
                delta=p[edge[:,1]]-start
                pos=(start[:,None,:]+delta[:,None,:]*self.frac).reshape(-1,3)
                for label,d in self.views.items():
                    direction=tuple(d)
                    it=(k for k,point in enumerate((pos+self.bias*d).tolist())
                        if tree.ray_cast(point,direction)[0] is None)
                    found=np.fromiter(it,dtype=np.int32)
                    if not len(found):
                        continue
                    idx=found//self.frac.shape[1]
                    lengths=np.linalg.norm(np.cross(delta[idx],d),axis=1)/self.frac.shape[1]
                    length=float(lengths.sum())
                    if length>0:
                        result["roots"].setdefault(name,{})[label]=dict(mm=round(length,6),
                            sample=edge[idx[lengths.argmax()]].tolist())
        return result


def frames(data):
    b=np.asarray(data["basis"],dtype=float)
    require(b.ndim==2 and b.shape[1]==3 and len(b)>0 and np.isfinite(b).all(),"invalid basis")
    require(data["labels"].dtype.kind=="U" and data["labels"].ndim==1,"unicode row labels required")
    labels=data["labels"].tolist()
    require(labels and all(labels) and len(set(labels))==len(labels),"nonempty distinct row IDs")
    if "poses" in data:
        require("weights" not in data and "deltas" not in data,"use one mode")
        p=data["poses"]
        require(p.shape==(len(labels),*b.shape) and np.isfinite(p).all(),"sample shape")
        for name,q in zip(labels,p):
            yield name,q
    else:
        delta=data["deltas"]
        weights=data["weights"]
        require(delta.ndim==3 and len(delta)>0 and delta.shape[1:]==b.shape and weights.shape==(len(labels),len(delta)),
                "linear sample shape")
        require(np.isfinite(weights).all() and np.isfinite(delta).all(),"nonfinite coefficients")
        # Only for fixed, empirically verified linear output. Do not normalize or clip.
        mat=delta.reshape(len(delta),-1).astype(float)
        for j in range(0,len(labels),32):
            pts=b+(weights[j:j+32]@mat).reshape(-1,*b.shape)
            yield from zip(labels[j:j+32],pts)


def run(a):
    from bpy import app
    require(app.background,"background Blender only")
    out=a.out.resolve()
    require(not a.out.is_symlink() and out.suffix.lower()==".json" and out.parent.is_dir(),"new .json report expected")
    require(not any((q/".git").exists()for q in [out.parent,*out.parents]),"report outside Git only")
    require(a.limit_mm>=0 and math.isfinite(a.limit_mm),"invalid limit")
    fp={"schema":VERSION,"sha256":digest(a.samples),"tool":digest(__file__),"blender":app.version_string,
        "self_zones":a.self_zones,"bias_mm":a.bias_mm,"yaws":a.yaws,"pitches":a.pitches,"divisions":a.divisions,"limit_mm":a.limit_mm}
    if out.exists():
        require(a.reuse and not out.is_symlink() and json.loads(out.read_text("utf8"))["inputs"]==fp,
                "existing report or invalid cache")
        print("CACHED",out.name)
        return
    start=time.perf_counter()
    groups=collections.defaultdict(lambda:dict(rows=0,flagged=0,max_root_mm=0.,contacts={},worst=None))
    records=[];cache={}
    with np.load(a.samples,allow_pickle=False)as data:
        require(str(data["schema"].item())==VERSION,"wrong schema")
        guard=OralGuard(data["basis"],data,{n:data["root_"+n]for n in ("upper","lower")},
                        a.yaws,a.pitches,a.divisions,a.bias_mm,a.self_zones)
        base=guard.scan(data["basis"])
        used=np.unique(np.concatenate(list(guard.tri.values())))
        for label,q in frames(data):
            signature=hashlib.blake2b(np.ascontiguousarray(q[used],dtype="<f8"),digest_size=20).digest()
            if signature not in cache:
                cache[signature]=guard.scan(q)
            scan=cache[signature]
            group=groups[label.split("/",1)[0]]
            group["rows"]+=1
            peak=max((value["mm"] for side in scan["roots"].values()for value in side.values()),default=0.)
            if peak>group["max_root_mm"]:
                group["max_root_mm"]=peak;group["worst"]=label
            if scan["contacts"] or peak>a.limit_mm:
                group["flagged"]+=1
                for k in scan["contacts"]:group["contacts"][k]=group["contacts"].get(k,0)+1
                records.append(dict(id=label,**scan))
    count=sum(g["rows"] for g in groups.values())
    payload=dict(inputs=fp,rows=count,unique_meshes=len(cache),seconds=round(time.perf_counter()-start,4),
                 neutral=base,groups=dict(groups),flagged=records)
    with out.open("x",encoding="utf8")as f:
        json.dump(payload,f,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    print("ORAL_SCAN",count,"rows",len(cache),"unique",len(records),"flagged",payload["seconds"],"s")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("samples",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--yaws",type=float,nargs="+",default=[0,-25,25,-42,42,-65,65,-90,90])
    p.add_argument("--pitches",type=float,nargs="+",default=[0])
    p.add_argument("--divisions",type=int,default=5)
    p.add_argument("--self-zones", choices=ZONES, nargs="+", default=[])
    p.add_argument("--bias-mm",type=float,default=.012)
    p.add_argument("--limit-mm",type=float,default=.12)
    p.add_argument("--reuse",action="store_true")
    run(p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None))


if __name__=="__main__":
    main()
