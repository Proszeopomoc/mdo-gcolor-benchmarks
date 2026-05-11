#!/usr/bin/env python3
import argparse, csv, hashlib, json, random, time, zipfile
from pathlib import Path
from datetime import datetime
from collections import Counter

RUN_PREFIX = "MDO_GCOLOR_REPAIR_V02"

def now_id():
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def sha256_file(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):
            h.update(b)
    return h.hexdigest()

def read_dimacs(path):
    n=None; edges=[]
    with open(path,"r",encoding="utf-8",errors="replace") as f:
        for line in f:
            line=line.strip()
            if not line or line.startswith("c"): continue
            p=line.split()
            if p[0]=="p": n=int(p[2])
            elif p[0]=="e":
                u=int(p[1])-1; v=int(p[2])-1
                if u!=v: edges.append((u,v))
    return n,edges

def load_cert(path,n):
    colors=[None]*n
    with open(path,"r",encoding="utf-8",errors="replace") as f:
        r=csv.DictReader(f)
        for row in r:
            v=int(row["vertex_1based"])-1
            c=int(row["color_0based"])
            colors[v]=c
    if any(x is None for x in colors):
        raise ValueError("certificate missing vertices")
    return colors

def conflicts(colors,edges):
    bad=[]; freq=Counter()
    for u,v in edges:
        if colors[u]==colors[v]:
            bad.append((u,v,colors[u]))
            freq[u]+=1; freq[v]+=1
    return bad,freq

def validate(colors,edges,k):
    bad,_=conflicts(colors,edges)
    return {
        "valid": len(bad)==0 and min(colors)>=0 and max(colors)<k,
        "conflicts": len(bad),
        "max_color": max(colors),
        "colors_used": len(set(colors)),
    }

def build_adj(n,edges):
    adj=[set() for _ in range(n)]
    for u,v in edges:
        adj[u].add(v); adj[v].add(u)
    return adj

def recolor_delta(colors, adj, v, newc):
    old=colors[v]
    if old==newc: return 0
    before=sum(1 for u in adj[v] if colors[u]==old)
    after=sum(1 for u in adj[v] if colors[u]==newc)
    return after-before

def greedy_saturate(colors,adj,k,hot_vertices):
    changed=0
    for v in hot_vertices:
        old=colors[v]
        best=old
        best_delta=0
        for c in range(k):
            d=recolor_delta(colors,adj,v,c)
            if d<best_delta:
                best_delta=d; best=c
        if best!=old:
            colors[v]=best; changed+=1
    return changed

def kempe_swap(colors, adj, a, b, start):
    # component induced by colors a/b containing start; swap a<->b
    stack=[start]; seen={start}
    while stack:
        v=stack.pop()
        for u in adj[v]:
            if u not in seen and colors[u] in (a,b):
                seen.add(u); stack.append(u)
    new=list(colors)
    for v in seen:
        if new[v]==a: new[v]=b
        elif new[v]==b: new[v]=a
    return new,seen

def write_cert(run_dir,graph,colors,edges,k,meta):
    cert=run_dir/"coloring_certificate.csv"
    with cert.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["vertex_1based","color_0based"])
        for i,c in enumerate(colors,1): w.writerow([i,c])
    val=validate(colors,edges,k)
    result=dict(meta); result.update(val)
    result["certificate_sha256"]=sha256_file(cert)
    result["graph_sha256"]=sha256_file(graph)
    (run_dir/"VALIDATION.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return cert,result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--graph",required=True)
    ap.add_argument("--cert",required=True)
    ap.add_argument("--k",type=int,required=True)
    ap.add_argument("--seconds",type=int,default=600)
    ap.add_argument("--seed",type=int,default=20260515)
    args=ap.parse_args()

    root=Path(__file__).resolve().parents[1]
    run_id=f"{RUN_PREFIX}_{now_id()}"
    run_dir=root/"02_RUNS"/run_id
    run_dir.mkdir(parents=True,exist_ok=True)

    n,edges=read_dimacs(args.graph)
    adj=build_adj(n,edges)
    rng=random.Random(args.seed)
    colors=load_cert(args.cert,n)

    start_val=validate(colors,edges,args.k)
    print("===",RUN_PREFIX,"===")
    print("RUN:",run_dir)
    print("START:",start_val)

    best=list(colors)
    best_bad_count=start_val["conflicts"]
    steps=0
    deadline=time.time()+args.seconds

    while time.time()<deadline:
        steps+=1
        bad,freq=conflicts(colors,edges)

        if len(bad)<best_bad_count:
            best=list(colors); best_bad_count=len(bad)
            print(f"NEW_BEST step={steps} conflicts={best_bad_count}")
            if best_bad_count==0: break

        if not bad: break

        hot=list(dict.fromkeys([x for e in bad for x in e[:2]]))
        hot += [v for v,_ in freq.most_common(30)]
        hot=list(dict.fromkeys(hot))

        changed=greedy_saturate(colors,adj,args.k,hot)

        bad2,_=conflicts(colors,edges)
        if len(bad2)==0:
            best=list(colors); best_bad_count=0
            print(f"FOUND_BY_GREEDY step={steps}")
            break

        # Kempe-chain moves around conflict vertices.
        bad,_=conflicts(colors,edges)
        improved=False
        for u,v,c0 in bad[:10]:
            for start in (u,v):
                current=colors[start]
                for c in range(args.k):
                    if c==current: continue
                    trial,comp=kempe_swap(colors,adj,current,c,start)
                    bc=len(conflicts(trial,edges)[0])
                    if bc < len(bad2):
                        colors=trial
                        improved=True
                        break
                if improved: break
            if improved: break

        if not improved and changed==0:
            # controlled perturb only near conflict core
            bad,_=conflicts(colors,edges)
            core=list(dict.fromkeys([x for e in bad for x in e[:2]]))
            if core:
                v=rng.choice(core)
                colors[v]=rng.randrange(args.k)

    cert,result=write_cert(run_dir,args.graph,best,edges,args.k,{
        "run_id":run_id,
        "k":args.k,
        "steps":steps,
        "start_conflicts":start_val["conflicts"],
        "best_conflicts":best_bad_count,
        "source_certificate":args.cert,
        "source_certificate_sha256":sha256_file(args.cert),
    })

    report={"run_id":run_id,"final_status":"VALID_COLORING_FOUND" if result["valid"] else "NO_VALID_COLORING_IN_TIME",**result}
    (run_dir/"REPORT.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    (run_dir/"REPORT.md").write_text("# MDO Solver graph coloring repair V02\n\n"+json.dumps(report,indent=2),encoding="utf-8")

    zp=Path(str(run_dir)+".zip")
    with zipfile.ZipFile(zp,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(run_dir.rglob("*")):
            if p.is_file(): z.write(p,p.relative_to(run_dir.parent))

    print("\n=== RESULT ===")
    print(json.dumps(report,indent=2))
    print("OUT:",run_dir)
    print("CERT:",cert)
    print("ZIP:",zp)
    print("ZIP_SHA256:",sha256_file(zp))

if __name__=="__main__":
    main()
