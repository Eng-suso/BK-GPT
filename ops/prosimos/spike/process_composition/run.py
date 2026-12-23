"""Esegue con Prosimos gli scenari di build.py e ne misura attese e utilizzo (media e IC 95% su 10 semi)."""
import csv,io,json,sys,time,statistics as st
from collections import defaultdict
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"runner")); import runner
D=Path(sys.argv[1]); runner.DATA_DIR=D/"tmp"
def ts(x): return datetime.fromisoformat(x).timestamp()
def one(name,seed):
    meta=json.load(open(D/f"{name}.meta")); t=time.time()
    r=runner.simulate((D/f"{name}.bpmn").read_bytes(),(D/f"{name}.json").read_bytes(),meta["cases"],"2026-01-05T09:00:00+00:00",seed,inline_log=True)
    el=time.time()-t; rows=list(csv.DictReader(io.StringIO(r["EventLogCsv"])))
    cases=defaultdict(list); wait=defaultdict(list)
    for x in rows: cases[x["case_id"]].append(x)
    arr=[];e2e=[];ra=[]
    for c in cases.values():
        c.sort(key=lambda x:ts(x["start_time"])); seen=0
        a=ts(c[0]["enable_time"]); arr.append(a); e2e.append((ts(c[-1]["end_time"])-a)/86400) if len(c)==7 else None
        for x in c:
            n=x["activity"]
            if n=="Approva": n="Approva richiesta" if not seen else "Approva pagamento"; seen=1
            wait[n].append((ts(x["start_time"])-ts(x["enable_time"]))/3600)
            if n=="Approva richiesta": ra.append((ts(x["end_time"])-a)/3600)
    return dict(sec=el,ra=st.mean(ra),e2e=st.mean(e2e) if e2e else None,wait={k:st.mean(v) for k,v in wait.items()},res=json.loads(json.loads(r["ResourceUtilization"])),n=len(rows))
if __name__=="__main__":
    seeds=range(int(sys.argv[3]))
    for name in sys.argv[2].split(","):
        rs=[one(name,s) for s in seeds]
        ci=lambda v:(round(st.mean(v),2),round(2.262*st.stdev(v)/len(v)**.5,2) if len(v)>1 else None)
        print("==",name,"eventi",rs[0]["n"],"sec/run",round(st.mean(r["sec"] for r in rs),1))
        print("  RA: arrivo->approvazione, ore orologio",ci([r["ra"] for r in rs]))
        if rs[0]["e2e"]: print("  end-to-end casi completi, giorni orologio",ci([r["e2e"] for r in rs]))
        for k in rs[0]["wait"]: print("   attesa h",k,ci([r["wait"][k] for r in rs]))
        k=rs[0]["res"][0].keys(); u=defaultdict(list)
        for r in rs:
            g=defaultdict(list)
            for x in r["res"]: g[x["Resource name"].rsplit("_",1)[0]].append(float(x["Utilization Ratio"]))
            for a,b in g.items(): u[a].append(st.mean(b))
        print("   utilizzo",{a:ci(b) for a,b in u.items()})
