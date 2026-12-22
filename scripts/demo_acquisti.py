"""La demo degli acquisti (BPI Challenge 2019) dentro un DeliR acceso.

Crea un cliente dimostrativo con due processi, usando le stesse API del
frontend, cosi' a schermo c'e' solo cio' che il prodotto calcola davvero:

- "Acquisto imballaggi - come viene raccontato": il disegno a 5 passi e l'export
  completo del gestionale (aderenza, passi fuori dal disegno);
- "Acquisto imballaggi - come succede davvero": il disegno con lo sblocco e la
  scadenza di pagamento, l'As-Is simulato, tre alternative e, per la verifica,
  gli ordini da giugno in poi, che non hanno contribuito ai parametri.

I tempi dell'As-Is si ricavano qui dagli ordini creati prima di giugno: e' il
lavoro che fa il consulente, DeliR non li propone da solo. Vengono stampati, per
poterli dichiarare. Il file non dice quando un passo inizia ne' quanto costa:
i passi sono istantanei, i tempi stanno nelle attese e il costo resta zero.

    uv run python scripts/demo_acquisti.py                            # DeliR su http://127.0.0.1:8000
    uv run python scripts/demo_acquisti.py --api http://127.0.0.1:8010 --out demo.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from typing import Any
from xml.sax.saxutils import quoteattr

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.schemas.simulation import ScenarioTemplateResponse  # noqa: E402
from backend.simulation.draft_request import expected_request_body  # noqa: E402
from backend.simulation.scenario_patch import apply_scenario_patch  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "datasets" / "bpic2019-demo"
CLIENT = "Demo acquisti (dati pubblici BPI 2019)"
#: Gli ordini creati prima danno i tempi, quelli dopo servono solo a verificare.
SPLIT = "2018-06-01"
SEED = 20190
CASES = 1000
REPLICATIONS = 5
DAY_MINUTES = 1440.0
MAPPING = {
    "case_id": ["ID ordine"], "activity": ["Attività"], "timestamp": "Data ora", "resource": "Utente",
}
ORDER, DELIVERY, ISSUED, BOOKED, UNBLOCKED, PAID = (
    "Crea ordine", "Registra consegna", "Il fornitore emette fattura", "Registra fattura", "Sblocca pagamento", "Paga fattura",
)

# id -> (tipo, nome, x, y, definizione dell'evento)
NODES = {
    "Inizio": ("startEvent", "Serve merce", 60, 232, None),
    "Ordine": ("userTask", ORDER, 140, 210, None),
    "Apri": ("parallelGateway", "", 305, 225, None),
    "AttesaMerce": ("intermediateCatchEvent", "Arrivo merce", 392, 92, "message"),
    "Consegna": ("userTask", DELIVERY, 470, 70, None),
    "AttesaEmissione": ("intermediateCatchEvent", "Arrivo fattura", 392, 232, "message"),
    "Emissione": ("task", ISSUED, 470, 210, None),
    "Dividi": ("parallelGateway", "", 635, 225, None),
    "Pronta": ("parallelGateway", "", 720, 85, None),
    "AttesaRegistrazione": ("intermediateCatchEvent", "In coda", 812, 92, "conditional"),
    "Fattura": ("userTask", BOOKED, 890, 70, None),
    "Bloccata": ("exclusiveGateway", "Bloccata?", 1055, 85, None),
    "AttesaSblocco": ("intermediateCatchEvent", "Verifica", 1062, 202, "conditional"),
    "Sblocco": ("userTask", UNBLOCKED, 1140, 180, None),
    "Unisci": ("exclusiveGateway", "", 1305, 85, None),
    "AttesaGiro": ("intermediateCatchEvent", "Giro pagamenti", 1400, 92, "conditional"),
    "Scadenza": ("intermediateCatchEvent", "Scadenza", 812, 342, "timer"),
    "Pagabile": ("parallelGateway", "", 1393, 335, None),
    "Pagamento": ("userTask", PAID, 1490, 320, None),
    "Fine": ("endEvent", "Fattura pagata", 1660, 342, None),
}
FLOWS = {
    "f1": ("Inizio", "Ordine", ""), "f2": ("Ordine", "Apri", ""),
    "f3": ("Apri", "AttesaMerce", ""), "f4": ("AttesaMerce", "Consegna", ""), "f5": ("Consegna", "Pronta", ""),
    "f6": ("Apri", "AttesaEmissione", ""), "f7": ("AttesaEmissione", "Emissione", ""), "f8": ("Emissione", "Dividi", ""),
    "f9": ("Dividi", "Pronta", ""), "f10": ("Dividi", "Scadenza", ""), "f11": ("Scadenza", "Pagabile", ""),
    "f12": ("Pronta", "AttesaRegistrazione", ""), "f13": ("AttesaRegistrazione", "Fattura", ""), "f14": ("Fattura", "Bloccata", ""),
    "f_libera": ("Bloccata", "Unisci", "No"), "f_bloccata": ("Bloccata", "AttesaSblocco", "Sì"),
    "f15": ("AttesaSblocco", "Sblocco", ""), "f16": ("Sblocco", "Unisci", ""),
    "f17": ("Unisci", "AttesaGiro", ""), "f18": ("AttesaGiro", "Pagabile", ""),
    "f19": ("Pagabile", "Pagamento", ""), "f20": ("Pagamento", "Fine", ""),
}


def _size(kind: str) -> tuple[int, int]:
    if kind.endswith("Event"):
        return 36, 36
    return (50, 50) if kind.endswith("Gateway") else (120, 80)


def _route(source: str, target: str) -> list[tuple[float, float]]:
    kind, _, x, y, _ = NODES[source]
    other, _, tx, ty, _ = NODES[target]
    (w, h), (tw, th) = _size(kind), _size(other)
    cx, cy, tcx, tcy = x + w / 2, y + h / 2, tx + tw / 2, ty + th / 2
    if cy == tcy:
        return [(x + w, cy), (tx, tcy)]
    if cx == tcx:
        return [(cx, y + h if tcy > cy else y), (tcx, ty if tcy > cy else ty + th)]
    if kind.endswith("Gateway") and target != "Pronta":
        return [(cx, y + h if tcy > cy else y), (cx, tcy), (tx, tcy)]
    return [(x + w, cy), (tcx, cy), (tcx, ty if tcy > cy else ty + th)]


def real_process_bpmn() -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
        'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Defs" targetNamespace="http://delir.ai/demo">',
        '  <bpmn:process id="AcquistoReale" name="Acquisto imballaggi, come succede davvero" isExecutable="false">',
    ]
    for node, (kind, name, _x, _y, definition) in NODES.items():
        label = f" name={quoteattr(name)}" if name else ""
        body = f"<bpmn:{definition}EventDefinition />" if definition else ""
        lines.append(f'    <bpmn:{kind} id="{node}"{label}>{body}</bpmn:{kind}>')
    for flow, (source, target, name) in FLOWS.items():
        label = f" name={quoteattr(name)}" if name else ""
        lines.append(f'    <bpmn:sequenceFlow id="{flow}"{label} sourceRef="{source}" targetRef="{target}" />')
    lines += ["  </bpmn:process>", '  <bpmndi:BPMNDiagram id="Diagramma"><bpmndi:BPMNPlane id="Piano" bpmnElement="AcquistoReale">']
    for node, (kind, name, x, y, _) in NODES.items():
        w, h = _size(kind)
        label = ""
        if name and kind.endswith("Event"):
            label = f'<bpmndi:BPMNLabel><dc:Bounds x="{x - 27}" y="{y + 40}" width="90" height="27" /></bpmndi:BPMNLabel>'
        elif name and kind.endswith("Gateway"):
            label = f'<bpmndi:BPMNLabel><dc:Bounds x="{x - 20}" y="{y - 32}" width="90" height="27" /></bpmndi:BPMNLabel>'
        marker = ' isMarkerVisible="true"' if kind == "exclusiveGateway" else ""
        lines.append(f'    <bpmndi:BPMNShape id="{node}_di" bpmnElement="{node}"{marker}><dc:Bounds x="{x}" y="{y}" width="{w}" height="{h}" />{label}</bpmndi:BPMNShape>')
    for flow, (source, target, name) in FLOWS.items():
        points = _route(source, target)
        label = ""
        if name:
            px, py = points[0]
            label = f'<bpmndi:BPMNLabel><dc:Bounds x="{px + 8}" y="{py + 6}" width="20" height="14" /></bpmndi:BPMNLabel>'
        waypoints = "".join(f'<di:waypoint x="{px:g}" y="{py:g}" />' for px, py in points)
        lines.append(f'    <bpmndi:BPMNEdge id="{flow}_di" bpmnElement="{flow}">{waypoints}{label}</bpmndi:BPMNEdge>')
    return "\n".join([*lines, "  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>", "</bpmn:definitions>"]) + "\n"


def read_rows() -> list[dict[str, str]]:
    with (DATA / "acquisti-imballaggi.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def first_times(rows: list[dict[str, str]]) -> dict[str, dict[str, datetime]]:
    """Per ogni ordine la prima volta di ogni attivita'."""
    cases: dict[str, dict[str, datetime]] = defaultdict(dict)
    for row in rows:
        moment = datetime.fromisoformat(row["Data ora"].replace("Z", "+00:00"))
        steps = cases[row["ID ordine"]]
        steps[row["Attività"]] = min(steps.get(row["Attività"], moment), moment)
    return cases


def measure(cases: list[dict[str, datetime]]) -> dict[str, tuple[float, float]]:
    """Media e deviazione, in giorni, delle attese dell'As-Is; ``blocco`` e' la quota di ordini sbloccati."""
    paid = [c for c in cases if all(step in c for step in (ORDER, DELIVERY, ISSUED, BOOKED, PAID))]

    def spread(values: list[float]) -> tuple[float, float]:
        # Una fattura datata prima dell'ordine capita: non e' un'attesa.
        usable = [value for value in values if value > 0]
        return mean(usable), pstdev(usable)

    def days(late: datetime, early: datetime) -> float:
        return (late - early).total_seconds() / 86400

    return {
        "AttesaMerce": spread([days(c[DELIVERY], c[ORDER]) for c in paid]),
        "AttesaEmissione": spread([days(c[ISSUED], c[ORDER]) for c in paid]),
        "AttesaRegistrazione": spread([days(c[BOOKED], max(c[DELIVERY], c[ISSUED])) for c in paid]),
        "AttesaSblocco": spread([days(c[UNBLOCKED], c[BOOKED]) for c in paid if UNBLOCKED in c]),
        # Chi e' registrato presto e senza blocco viene pagato alla scadenza: li' la si vede.
        "Scadenza": spread([days(c[PAID], c[ISSUED]) for c in paid if days(c[BOOKED], c[ISSUED]) < 20 and UNBLOCKED not in c]),
        # Chi e' registrato a scadenza passata viene pagato al primo giro utile.
        "AttesaGiro": spread([days(c[PAID], c[BOOKED]) for c in paid if days(c[BOOKED], c[ISSUED]) > 65]),
        "blocco": (mean(1.0 if UNBLOCKED in c else 0.0 for c in paid), 0.0),
    }


def as_is_draft(measures: dict[str, tuple[float, float]], days_covered: float, cases: int) -> dict:
    def wait(element: str) -> dict:
        average, deviation = measures[element]
        return {
            "meanMinutes": round(average * DAY_MINUTES), "stdMinutes": round(deviation * DAY_MINUTES),
            "minMinutes": 0, "maxMinutes": round((average + 6 * deviation) * DAY_MINUTES),
            "distribution": "norm" if element == "Scadenza" else "lognorm",
        }

    blocked = round(measures["blocco"][0] * 100)
    always = [{"from_day": "MONDAY", "to_day": "SUNDAY", "begin": "00:00:00", "end": "23:59:59"}]
    return {
        "scenarioName": "As-Is", "totalCases": CASES, "replications": REPLICATIONS,
        "arrivalIntervalMinutes": round(days_covered * DAY_MINUTES / cases), "defaultTaskMinutes": 1,
        "arrival": {"distribution": "expon", "calendarId": "sempre"},
        "calendars": [{"id": "sempre", "name": "Tutti i giorni (i tempi del file includono notti e festivi)", "periods": always}],
        "resources": [{"id": "ufficio", "name": "Uffici coinvolti", "amount": 50, "costPerHour": 0, "calendarId": "sempre", "parametersConfirmed": True}],
        "tasks": {
            node: {"meanMinutes": 0, "distribution": "fixed", "resourceId": "ufficio", "assignmentSource": "manual"}
            for node, (kind, *_rest) in NODES.items() if kind.endswith("ask")
        },
        "gateways": {"Bloccata": {"f_libera": 100 - blocked, "f_bloccata": blocked}},
        "waits": {node: wait(node) for node, (*_rest, definition) in NODES.items() if definition},
        "sla": {"target": 90, "unit": "days", "sharePercent": 70},
    }


def alternatives(draft: dict) -> list[tuple[str, list[dict]]]:
    unblock = {"op": "set", "path": ["gateways", "Bloccata"], "value": {"f_libera": 100, "f_bloccata": 0}}
    queue = {**draft["waits"]["AttesaRegistrazione"], "meanMinutes": 10 * 1440, "stdMinutes": 8 * 1440}
    register = {"op": "set", "path": ["waits", "AttesaRegistrazione"], "value": queue}
    return [("Nessun pagamento bloccato", [unblock]), ("Fatture registrate in 10 giorni", [register]), ("Tutte e due", [unblock, register])]


class Delir:
    def __init__(self, base: str, tenant: str) -> None:
        self.http = httpx.Client(base_url=f"{base.rstrip('/')}/v1/workspace", headers={"X-DeliR-Tenant-ID": tenant}, timeout=180, trust_env=False)

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.http.request(method, path, **kwargs)
        if response.is_error:
            raise SystemExit(f"{method} {path}: {response.status_code} {response.text[:500]}")
        return response.json()

    def process(self, project_id: str, name: str, bpmn: str) -> dict:
        process = self.call("POST", f"/projects/{project_id}/processes", json={"name": name, "stage": "AS-IS"})
        self.call("PUT", f"/bpmn-models/{process['bpmn_model_id']}", json={"xml": bpmn})
        return process

    def event_log(self, process_id: str, name: str, payload: bytes) -> str:
        log = self.call("POST", f"/processes/{process_id}/event-logs", files={"file": (name, payload, "text/csv")})
        self.call("POST", f"/event-logs/{log['id']}/mapping", json={"mapping": MAPPING})
        return log["id"]

    def run_scenario(self, model_id: str, workspace: dict, scenario: dict, template: ScenarioTemplateResponse) -> dict:
        baseline = workspace["baseline"]
        draft = baseline["draft"] if scenario is baseline else apply_scenario_patch(baseline["draft"], scenario["patch"])[0]
        name = scenario["name"] if scenario is baseline else f"{scenario['label']} · {scenario['name']}"
        body = expected_request_body(draft, name, template)
        ref = {"id": scenario["id"], "revision": scenario["revision"], "baseline_revision": baseline["revision"]}
        return self.call("POST", f"/bpmn-models/{model_id}/simulation-runs", json={**body, "seed": workspace["seed"], "workspace_scenario": ref})

    def wait_runs(self, model_id: str, timeout: float) -> list[dict]:
        end = time.monotonic() + timeout
        while True:
            runs = self.call("GET", f"/bpmn-models/{model_id}/simulation-runs")
            if all(run["status"] != "pending" for run in runs):
                return runs
            if time.monotonic() > end:
                raise SystemExit("Le simulazioni non sono finite in tempo.")
            time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--tenant", default="local", help="lo spazio di lavoro in cui creare la demo")
    parser.add_argument("--out", type=Path, help="dove salvare id e risultati")
    args = parser.parse_args()
    delir = Delir(args.api, args.tenant)

    if any(client["name"] == CLIENT for client in delir.call("GET", "/clients")):
        raise SystemExit(f"Il cliente «{CLIENT}» c'e' gia': la demo e' pronta. Per rifarla, elimina prima quel cliente.")

    rows = read_rows()
    cases = first_times(rows)
    split = datetime.fromisoformat(f"{SPLIT}T00:00:00+00:00")
    created = {case: min(steps.values()) for case, steps in cases.items()}
    before = [case for case, start in created.items() if start < split]
    measures = measure([cases[case] for case in before])
    covered = (max(created[c] for c in before) - min(created[c] for c in before)).total_seconds() / 86400
    draft = as_is_draft(measures, covered, len(before))
    print(f"Tempi ricavati da {len(before)} ordini creati prima del {SPLIT} (media e deviazione, giorni):")
    for name, (average, deviation) in measures.items():
        print(f"  {name}: {average:.0%}" if name == "blocco" else f"  {name}: {average:.1f} ± {deviation:.1f}")

    later = io.StringIO()
    writer = csv.DictWriter(later, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(row for row in rows if created[row["ID ordine"]] >= split)

    client = delir.call("POST", "/clients", json={"name": CLIENT, "sector": "Manifattura"})
    project = delir.call("POST", "/projects", json={"client_id": client["id"], "name": "Acquisti: il processo raccontato e quello vero"})
    told = delir.process(project["id"], "Acquisto imballaggi, come viene raccontato", (DATA / "processo-raccontato.bpmn").read_text(encoding="utf-8"))
    real = delir.process(project["id"], "Acquisto imballaggi, come succede davvero", real_process_bpmn())
    told_log = delir.event_log(told["id"], "acquisti-imballaggi.csv", (DATA / "acquisti-imballaggi.csv").read_bytes())
    check_log = delir.event_log(real["id"], "acquisti-da-giugno.csv", later.getvalue().encode())

    model_id = real["bpmn_model_id"]
    template = ScenarioTemplateResponse.model_validate(delir.call("POST", f"/bpmn-models/{model_id}/simulation-template", json={}))
    workspace = delir.call("PUT", f"/bpmn-models/{model_id}/simulation-scenarios/baseline", json={"name": "As-Is", "draft": draft, "seed": SEED})
    for name, patch in alternatives(draft):
        workspace = delir.call("POST", f"/bpmn-models/{model_id}/simulation-scenarios", json={"name": name, "patch": patch})
    # L'As-Is per ultimo: "Reale contro simulato" propone la simulazione piu' recente.
    for scenario in [*workspace["alternatives"], workspace["baseline"]]:
        delir.run_scenario(model_id, workspace, scenario, template)
        runs = delir.wait_runs(model_id, timeout=600)

    failed = [run for run in runs if run["status"] != "completed"]
    if failed:
        raise SystemExit(f"{len(failed)} simulazioni non riuscite: {failed[0].get('error') or failed[0]['status']}")
    results = {}
    for scenario in [workspace["baseline"], *workspace["alternatives"]]:
        own = [r for r in runs if (r["request"].get("workspace_scenario") or {}).get("id") == scenario["id"]]
        results[scenario["label"]] = {
            "name": scenario["name"], "run_ids": sorted(r["id"] for r in own),
            "mean_days": mean(r["summary"]["cycle"]["avg"] for r in own) / 86400,
            "p90_days": mean(r["summary"]["cycle"]["p90"] for r in own) / 86400,
            "within_90_days": mean(r["summary"]["sla"]["share_within"] for r in own) if own[0]["summary"].get("sla") else None,
        }
    # Lo stesso confronto di "Reale contro simulato": senza gli orari di inizio la verifica con intervalli non c'e'.
    actual = delir.call("GET", f"/event-logs/{check_log}/analysis")["summary"]["cycle"]
    out = {
        "project_id": project["id"], "told": {**told, "xml": None, "event_log_id": told_log}, "real": {**real, "xml": None, "event_log_id": check_log},
        "measures": measures, "results": results, "check": actual,
    }
    for label, row in results.items():
        print(f"{label:6} {row['name']}: media {row['mean_days']:.1f} g, 9 casi su 10 entro {row['p90_days']:.1f} g, entro 90 giorni {row['within_90_days'] or 0:.0%}")
    print(f"Ordini reali da giugno: media {actual['avg'] / 86400:.1f} g, 9 casi su 10 entro {actual['p90'] / 86400:.1f} g")
    if args.out:
        args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
