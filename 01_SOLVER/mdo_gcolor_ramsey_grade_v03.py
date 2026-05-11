#!/usr/bin/env python3
import argparse, csv, hashlib, json, random, time, zipfile
from pathlib import Path
from datetime import datetime
from collections import Counter, defaultdict

RUN_PREFIX = "MDO_GCOLOR_RAMSEY_GRADE_V03"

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
            if p[0]=="p":
                n=int(p[2])
            elif p[0]=="e":
                u=int(p[1])-1; v=int(p[2])-1
                if u!=v: edges.append((u,v))
    if n is None:
        raise ValueError("No DIMACS p line found")
    return n,edges

def build_adj(n,edges):
    adj=[set() for _ in range(n)]
    for u,v in edges:
        adj[u].add(v); adj[v].add(u)
    return adj

def conflicts(colors,edges):
    bad=[]; freq=Counter()
    pairfreq=Counter()
    for u,v in edges:
        if colors[u]==colors[v]:
            c=colors[u]
            bad.append((u,v,c))
            freq[u]+=1; freq[v]+=1
            pairfreq[(min(u,v),max(u,v),c)] += 1
    return bad,freq,pairfreq

def validate(colors,edges,k):
    bad,_,_=conflicts(colors,edges)
    return {
        "valid": len(bad)==0 and min(colors)>=0 and max(colors)<k,
        "conflicts": len(bad),
        "max_color": max(colors),
        "colors_used": len(set(colors)),
    }

def color_counts(colors, adj, v, k):
    cnt=[0]*k
    for u in adj[v]:
        cnt[colors[u]] += 1
    return cnt

def available_colors(colors, adj, v, k):
    used={colors[u] for u in adj[v]}
    return [c for c in range(k) if c not in used]

def saturation_score(colors, adj, v, k):
    used={colors[u] for u in adj[v]}
    return len(used), len(adj[v])

def greedy_dsatur_seed(n, adj, k, rng):
    colors=[-1]*n
    uncolored=set(range(n))

    # start from highest degree
    v=max(uncolored, key=lambda x: len(adj[x]))
    colors[v]=rng.randrange(k)
    uncolored.remove(v)

    while uncolored:
        v=max(uncolored, key=lambda x: saturation_score(colors_for_sat(colors,k), adj, x, k))
        used={colors[u] for u in adj[v] if colors[u] >= 0}
        legal=[c for c in range(k) if c not in used]
        if legal:
            colors[v]=rng.choice(legal)
        else:
            cnt=[0]*k
            for u in adj[v]:
                if colors[u]>=0: cnt[colors[u]]+=1
            colors[v]=min(range(k), key=lambda c: (cnt[c], rng.random()))
        uncolored.remove(v)

    return colors

def colors_for_sat(colors,k):
    # uncolored vertices get impossible color marker outside 0..k-1
    return [c if c>=0 else k+1 for c in colors]

def random_balanced_seed(n,k,rng):
    colors=[i%k for i in range(n)]
    rng.shuffle(colors)
    return colors

def recolor_delta(colors, adj, v, newc):
    old=colors[v]
    if old==newc: return 0
    before=sum(1 for u in adj[v] if colors[u]==old)
    after=sum(1 for u in adj[v] if colors[u]==newc)
    return after-before

def best_recolor(colors, adj, v, k, rng, tabu_until, step):
    old=colors[v]
    best=[]
    best_delta=None
    cnt=color_counts(colors,adj,v,k)

    for c in range(k):
        if c==old: continue
        if tabu_until.get((v,c),0) > step: continue
        d=cnt[c]-cnt[old]
        if best_delta is None or d<best_delta:
            best_delta=d; best=[c]
        elif d==best_delta:
            best.append(c)

    if not best:
        return old,0

    c=rng.choice(best)
    return c,best_delta

def forced_conflict_pass(colors, adj, edges, k, rng, tabu_until, step, max_vertices=80):
    bad,freq,_=conflicts(colors,edges)
    if not bad: return 0

    hot=[v for v,_ in freq.most_common(max_vertices)]
    changed=0

    for v in hot:
        c,d=best_recolor(colors,adj,v,k,rng,tabu_until,step)
        if c!=colors[v] and d<=0:
            old=colors[v]
            colors[v]=c
            tabu_until[(v,old)] = step + rng.randint(5,37)
            changed+=1

    return changed

def kempe_swap(colors, adj, a, b, start):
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

def kempe_escape(colors, adj, edges, k, rng, tries=120):
    base_bad=len(conflicts(colors,edges)[0])
    bad, freq, _ = conflicts(colors,edges)
    if not bad: return colors, True, base_bad

    core=list(dict.fromkeys([x for e in bad for x in e[:2]]))
    candidates=core + [v for v,_ in freq.most_common(20)]
    candidates=list(dict.fromkeys(candidates))

    best=list(colors)
    best_bad=base_bad

    for _ in range(tries):
        start=rng.choice(candidates)
        a=colors[start]
        b=rng.randrange(k)
        if a==b: continue
        trial,comp=kempe_swap(colors,adj,a,b,start)
        bc=len(conflicts(trial,edges)[0])
        if bc<best_bad:
            best=trial; best_bad=bc
            if bc==0: return best, True, bc

    return best, best_bad<base_bad, best_bad

def basin_signature(colors, edges):
    bad,_,_=conflicts(colors,edges)
    core=sorted(set(x for e in bad for x in e[:2]))
    return tuple(core[:30])

def write_certificate(run_dir, graph_path, colors, edges, k, meta):
    cert=run_dir/"coloring_certificate.csv"
    with cert.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["vertex_1based","color_0based"])
        for i,c in enumerate(colors,1):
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
    adj=build_adj(n,edges)

    deadline=time.time()+seconds
    best=None
    best_conf=10**18
    best_step=0
    steps=0
    restarts=0
    tabu_until={}
    basin_seen=Counter()

    while time.time()<deadline:
        restarts+=1

        if restarts % 3 == 1:
            colors=greedy_dsatur_seed(n,adj,k,rng)
        else:
            colors=random_balanced_seed(n,k,rng)

        local_noimp=0
        tabu_until={}

        while time.time()<deadline:
            steps+=1
            bad,freq,pairfreq=conflicts(colors,edges)
            bc=len(bad)

            if bc<best_conf:
                best=list(colors); best_conf=bc; best_step=steps
                print(f"NEW_BEST step={steps} restart={restarts} conflicts={bc}")
                if bc==0:
                    return best,steps,restarts,best_conf,best_step

            if bc==0:
                return colors,steps,restarts,0,steps

            sig=basin_signature(colors,edges)
            basin_seen[sig]+=1

            # Layer 1: forced conflict pass.
            changed=forced_conflict_pass(colors,adj,edges,k,rng,tabu_until,steps)

            bad2,_,_=conflicts(colors,edges)
            if len(bad2)<bc:
                local_noimp=0
                continue
            else:
                local_noimp+=1

            # Layer 2: exact best single recolor from conflict core.
            core=list(dict.fromkeys([x for e in bad2 for x in e[:2]]))
            hot=core + [v for v,_ in freq.most_common(30)]
            hot=list(dict.fromkeys(hot))

            best_move=None
            best_delta=None

            for v in hot:
                old=colors[v]
                cnt=color_counts(colors,adj,v,k)
                for c in range(k):
                    if c==old: continue
                    if tabu_until.get((v,c),0)>steps: continue
                    d=cnt[c]-cnt[old]
                    pressure=cnt[c]*1000 + rng.randint(0,99)
                    ev=d*100000 + pressure
                    if best_delta is None or ev<best_delta:
                        best_delta=ev
                        best_move=(v,c,d)

            if best_move:
                v,c,d=best_move
                old=colors[v]
                # accept neutral/worse occasionally for basin escape
                if d<=0 or rng.random()<0.02:
                    colors[v]=c
                    tabu_until[(v,old)] = steps + rng.randint(7,61)
                    continue

            # Layer 3: Kempe chain escape.
            if local_noimp>20 or basin_seen[sig]>5:
                trial,improved,bc2=kempe_escape(colors,adj,edges,k,rng,tries=160)
                if improved:
                    colors=trial
                    local_noimp=0
                    continue

            # Layer 4: controlled perturb around conflict family.
            if local_noimp>80:
                bad3,freq3,_=conflicts(colors,edges)
                core=list(dict.fromkeys([x for e in bad3 for x in e[:2]]))
                if not core:
                    break
                for v in core:
                    cnt=color_counts(colors,adj,v,k)
                    bestc=min(range(k), key=lambda c: (cnt[c], rng.random()))
                    if rng.random()<0.7:
                        colors[v]=bestc
                    else:
                        colors[v]=rng.randrange(k)
                local_noimp=0

            # restart if trapped around same 1..3 conflict basin too long
            if local_noimp>200 and bc<=3:
                break

    return best,steps,restarts,best_conf,best_step

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--graph",required=True)
    ap.add_argument("--k",type=int,required=True)
    ap.add_argument("--seconds",type=int,default=1200)
    ap.add_argument("--seed",type=int,default=20260516)
    args=ap.parse_args()

    root=Path(__file__).resolve().parents[1]
    run_id=f"{RUN_PREFIX}_{now_id()}"
    run_dir=root/"02_RUNS"/run_id
    run_dir.mkdir(parents=True,exist_ok=True)

    config=vars(args).copy()
    config.update({
        "run_id":run_id,
        "mode":"Ramsey-grade: DSATUR seed, forced conflict pass, tabu, basin memory, Kempe escape, controlled perturbation",
        "graph_sha256":sha256_file(args.graph)
    })
    (run_dir/"CONFIG.json").write_text(json.dumps(config,indent=2),encoding="utf-8")

    print("===",RUN_PREFIX,"===")
    print("RUN:",run_dir)
    print("GRAPH:",args.graph)
    print("K:",args.k)

    colors,steps,restarts,best_conf,best_step=solve(args.graph,args.k,args.seconds,args.seed,run_dir)

    n,edges=read_dimacs(args.graph)
    cert,val=write_certificate(run_dir,args.graph,colors,edges,args.k,{
        "run_id":run_id,
        "k":args.k,
        "steps":steps,
        "restarts":restarts,
        "best_conflicts":best_conf,
        "best_step":best_step
    })

    report={"run_id":run_id,"final_status":"VALID_COLORING_FOUND" if val["valid"] else "NO_VALID_COLORING_IN_TIME",**val}
    (run_dir/"REPORT.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    (run_dir/"REPORT.md").write_text("# MDO Solver Ramsey-grade graph coloring V03\n\n"+json.dumps(report,indent=2),encoding="utf-8")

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
