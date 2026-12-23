"""Compone processi DeliR indipendenti in un solo BPMN e li compila con la catena vera del repo."""
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
import xml.etree.ElementTree as ET
from backend.simulation.engine import get_engine
from backend.simulation.scenario_builder import baseline_for_bpmn, build_prosimos_scenario_from_model
from backend.simulation.ir.model import SimulationModel
from backend.simulation.log_processor import activity_name_to_element_id
B="http://www.omg.org/spec/BPMN/20100524/MODEL"; q=lambda t:f"{{{B}}}{t}"
OUT=sys.argv[1]
os.makedirs(OUT, exist_ok=True)

def proc(pid, nodes, flows):
    root=ET.Element(q("definitions"),{"targetNamespace":"x","id":"D"}); p=ET.SubElement(root,q("process"),{"id":pid,"isExecutable":"false"})
    for k,i,n in nodes: ET.SubElement(p,q(k),{"id":i,"name":n})
    for i,(a,b) in enumerate(flows): ET.SubElement(p,q("sequenceFlow"),{"id":f"f{i}","sourceRef":a,"targetRef":b})
    return ET.tostring(root,encoding="unicode")

# Gli stessi id in ogni figlio (start, end, t1...): e' cio' che succede con disegni nati separati.
RA=proc("P",[("startEvent","s","Richiesta ricevuta"),("userTask","t1","Compila richiesta"),("userTask","t2","Approva"),
  ("exclusiveGateway","g","Approvata?"),("endEvent","ok","Richiesta approvata"),("endEvent","ko","Richiesta respinta")],
  [("s","t1"),("t1","t2"),("t2","g"),("g","ok"),("g","ko")])
PO=proc("P",[("startEvent","s","Richiesta approvata"),("userTask","t1","Scegli fornitore"),("userTask","t2","Emetti ordine"),("endEvent","ok","Ordine inviato")],
  [("s","t1"),("t1","t2"),("t2","ok")])
GR=proc("P",[("startEvent","s","Ordine inviato"),("userTask","t1","Ricevi merce"),("userTask","t2","Registra fattura"),("userTask","t3","Approva"),("endEvent","ok","Pagamento autorizzato")],
  [("s","t1"),("t1","t2"),("t2","t3"),("t3","ok")])

def compose(children, links):
    """children: {key: xml}; links: {(key,endEvent): (key,startEvent)}. Un consegna diventa un arco."""
    root=ET.Element(q("definitions"),{"targetNamespace":"x","id":"D"}); p=ET.SubElement(root,q("process"),{"id":"MACRO","isExecutable":"false"})
    dropped={f"{k}__{e}" for k,e in links}|{f"{k}__{e}" for k,e in links.values()}
    into={}; 
    for (k,e),(k2,s) in links.items(): into[f"{k}__{e}"]=f"{k2}__{s}"
    flows=[]
    for key,xml in children.items():
        for el in ET.fromstring(xml).find(q("process")):
            el=copy.deepcopy(el)
            for a in ("id","sourceRef","targetRef","default","attachedToRef"):
                if el.get(a): el.set(a,f"{key}__{el.get(a)}")
            if el.tag==q("sequenceFlow"): flows.append(el)
            elif el.get("id") not in dropped: p.append(el)
    first={f.get("sourceRef"):f for f in flows if f.get("sourceRef") in into.values()}
    for f in flows:
        if f.get("sourceRef") in into.values(): continue
        if f.get("targetRef") in into: f.set("targetRef", first[into[f.get("targetRef")]].get("targetRef"))
        p.append(f)
    return ET.tostring(root,encoding="unicode")

RES={"rich":("Richiedenti",12),"resp":("Responsabili",5),"acq":("Ufficio acquisti",5),"mag":("Magazzino",4),"amm":("Amministrazione",4)}
DUR={"RA__t1":("rich",20),"RA__t2":("resp",21),"PO__t1":("acq",16),"PO__t2":("acq",10),"GR__t1":("mag",15),"GR__t2":("amm",12),"GR__t3":("resp",6)}

def scenario(xml, dur, resp, arrival_mean=288., name="x", cases=2000):
    eng=get_engine(); norm=eng.prepare_bpmn(xml); base=baseline_for_bpmn(norm,source_bpmn_xml=xml).model_dump(mode="python")
    cal=base["calendars"][0]["id"]
    used={r for r,_ in dur.values()}
    base["pools"]=[{"id":"pool","name":"Risorse","resources":[{"id":r,"name":n,"cost_per_hour":30,"amount":resp if r=="resp" else a,"calendar_id":cal} for r,(n,a) in RES.items() if r in used]}]
    for a in base["activities"]:
        r,m=dur[a["element_id"]]
        a["assignments"]=[{"resource_id":r,"duration":{"kind":"exponential","mean":m*60.,"minimum":0,"maximum":m*600.}}]
    base["arrival"]["interarrival"]={"kind":"exponential","mean":arrival_mean,"minimum":0,"maximum":arrival_mean*10}
    for g in base["gateways"]:
        for b in g["branches"]: 
            tgt=[f for f in ET.fromstring(norm).iter(q("sequenceFlow")) if f.get("id")==b["flow_id"]][0].get("id")
            b["probability"]=.85 if tgt.endswith("f3") else .15
    m=SimulationModel.model_validate(base); sc=build_prosimos_scenario_from_model(bpmn_xml=norm,model=m)
    open(f"{OUT}/{name}.bpmn","w").write(sc.bpmn_xml or norm); json.dump(sc.payload,open(f"{OUT}/{name}.json","w"))
    json.dump({"cases":cases,"ids":activity_name_to_element_id(norm),"n":len(m.activities)},open(f"{OUT}/{name}.meta","w"))
    return norm,m,base["calendars"][0]

if __name__=="__main__":
    ch={"RA":RA,"PO":PO,"GR":GR}; links={("RA","ok"):("PO","s"),("PO","ok"):("GR","s")}
    whole=compose(ch,links); solo=compose({"RA":RA},{})
    for n in (5,7):
        norm,m,cal=scenario(whole,DUR,n,name=f"e2e_{n}")
        scenario(solo,{k:v for k,v in DUR.items() if k.startswith("RA")},n,name=f"local_{n}")
    print("calendario",cal); print("attivita' composte",[a.element_id for a in m.activities])
    print("nome->id nel log:",activity_name_to_element_id(norm))
    # collaudo del percorso callActivity -> subProcess con il normalizer di oggi
    def called(child_xml):
        r=ET.fromstring(proc("M",[("startEvent","ms","i"),("subProcess","ca","Chiama"),("userTask","mt","Dopo"),("endEvent","me","f")],[("ms","ca"),("ca","mt"),("mt","me")]))
        s=[e for e in r.iter(q("subProcess"))][0]
        for el in ET.fromstring(child_xml).find(q("process")):
            for a in ("id","sourceRef","targetRef"):
                if el.get(a): el.set(a,"c__"+el.get(a))
            s.append(el)
        return ET.tostring(r,encoding="unicode")
    for n,x in (("un esito",PO),("due esiti",RA)):
        out=get_engine().prepare_bpmn(called(x)); print("srotolamento figlio con",n,"->",[t.get("name") for t in ET.fromstring(out).iter(q("task"))])
    call=proc("M",[("startEvent","ms","i"),("callActivity","ca","Chiama"),("endEvent","me","f")],[("ms","ca"),("ca","me")])
    print("callActivity ->",[(e.element_id,e.status,e.impact,e.note) if hasattr(e,'status') else e for e in get_engine().compatibility_report(call).elements if "ca"==getattr(e,'element_id',None)])
