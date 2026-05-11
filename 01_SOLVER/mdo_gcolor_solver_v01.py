#!/usr/bin/env python3
import argparse, csv, hashlib, json, random, time, zipfile
from pathlib import Path
from datetime import datetime
from collections import Counter

RUN_PREFIX = "MDO_GCOLOR_SOLVER_V01"

def now_id():
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def sha256_file(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):
            h.update(b)
    return h.hexdigest()

def read_dimacs(path):
    n=None
    edges=[]
    with open(path,"r",encoding="utf-8",errors="replace") as f:
        for line in f:
            line=line.strip()
            if not line or line.startswith("c"):
                continue
            parts=line.split()
            if parts[0]=="p":
                n=int(parts[2])
            elif parts[0]=="e":
                u=int(parts[1])-1
                v=int(parts[2])-1
                if u!=v:
                    edges.append((u,v))
    if n is None:
        raise ValueError("No p line found in DIMACS file")
    return n,edges

def conflicts(colors, edges):
    bad=[]
    freq=Counter()
    for u,v in edges:
        if colors[u]==colors[v]:
            bad.append((u,v,colors[u]))
            freq[u]+=1
            freq[v]+=1
    return bad,freq

def validate(colors, edges, k):
    bad,_=conflicts(colors,edges)
    return {
        "valid": len(bad)==0 and min(colors)>=0 and max(colors)<k,
        "conflicts": len(bad),
        "max_color": max(colors),
        "colors_used": len(set(colors)),
    }

def random_coloring(n,k,rng):
    return [rng.randrange(k) for _ in range(n)]

def repair_vertex(colors, v, adj, k):
    counts=[0]*k
    for u in adj[v]:
        counts[colors[u]]+=1
    best=min(range(k), key=lambda c: counts[c])
    colors[v]=best

def write_certificate(run_dir, graph_path, colors, edges, k, meta):
    cert = run_dir / "coloring_certificate.csv"
    with cert.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["vertex_1based","color_0based"])
        for i,c in enumerate(colors, start=1):
            w.writerow([i,c])

    val=validate(colors,edges,k)
    result=dict(meta)
    result.update(val)
    result["certificate_sha256"]=sha256_file(cert)
    result["graph_sha256"]=sha256_file(graph_path)

    (run_dir/"VALIDATION.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return cert,result

def solve(graph_path,k,seconds,seed,run_dir):
    rng=random.Random(seed)
    n,edges=read_dimacs(graph_path)
    adj=[set() for _ in range(n)]
    for u,v in edges:
        adj[u].add(v); adj[v].add(u)

    deadline=time.time()+seconds
    best_colors=None
    best_bad_count=10**18
    steps=0
    restarts=0

    while time.time()<deadline:
        restarts+=1
        colors=random_coloring(n,k,rng)
        noimp=0

        while time.time()<deadline:
            steps+=1
            bad,freq=conflicts(colors,edges)
            bc=len(bad)

            if bc<best_bad_count:
                best_bad_count=bc
                best_colors=list(colors)
                noimp=0
                print(f"NEW_BEST step={steps} restart={restarts} conflicts={bc}")
                if bc==0:
                    return best_colors,steps,restarts,best_bad_count
            else:
                noimp+=1

            if bc==0:
                return colors,steps,restarts,0

            hot=[v for v,_ in freq.most_common(64)]
            if not hot:
                break

            v=rng.choice(hot[:min(16,len(hot))])
            repair_vertex(colors,v,adj,k)

            if noimp>500:
                for v in hot[:min(20,len(hot))]:
                    if rng.random()<0.4:
                        colors[v]=rng.randrange(k)
                noimp=0

    return best_colors,steps,restarts,best_bad_count

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--graph",required=True)
    ap.add_argument("--k",type=int,required=True)
    ap.add_argument("--seconds",type=int,default=600)
    ap.add_argument("--seed",type=int,default=20260511)
    args=ap.parse_args()

    root=Path(__file__).resolve().parents[1]
    run_id=f"{RUN_PREFIX}_{now_id()}"
    run_dir=root/"02_RUNS"/run_id
    run_dir.mkdir(parents=True,exist_ok=True)

    config=vars(args).copy()
    config["run_id"]=run_id
    config["graph_sha256"]=sha256_file(args.graph)
    (run_dir/"CONFIG.json").write_text(json.dumps(config,indent=2),encoding="utf-8")

    print("===",RUN_PREFIX,"===")
    print("RUN:",run_dir)
    print("GRAPH:",args.graph)
    print("K:",args.k)

    colors,steps,restarts,best=solve(args.graph,args.k,args.seconds,args.seed,run_dir)

    n,edges=read_dimacs(args.graph)
    cert,val=write_certificate(run_dir,args.graph,colors,edges,args.k,{
        "run_id":run_id,
        "k":args.k,
        "steps":steps,
        "restarts":restarts,
        "best_conflicts":best,
    })

    report={
        "run_id":run_id,
        "final_status":"VALID_COLORING_FOUND" if val["valid"] else "NO_VALID_COLORING_IN_TIME",
        **val
    }
    (run_dir/"REPORT.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    (run_dir/"REPORT.md").write_text("# MDO Solver graph coloring run\n\n"+json.dumps(report,indent=2),encoding="utf-8")

    manifest=run_dir/"SHA256_MANIFEST.txt"
    with manifest.open("w",encoding="utf-8") as f:
        for p in sorted(run_dir.rglob("*")):
            if p.is_file() and p.name!="SHA256_MANIFEST.txt":
                f.write(f"{sha256_file(p)}  {p.relative_to(run_dir)}\n")

    zp=Path(str(run_dir)+".zip")
    with zipfile.ZipFile(zp,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(run_dir.rglob("*")):
            if p.is_file():
                z.write(p,p.relative_to(run_dir.parent))

    print("\n=== RESULT ===")
    print(json.dumps(report,indent=2))
    print("OUT:",run_dir)
    print("CERT:",cert)
    print("ZIP:",zp)
    print("ZIP_SHA256:",sha256_file(zp))

if __name__=="__main__":
    main()
