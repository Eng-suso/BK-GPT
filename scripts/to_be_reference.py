"""Il To-Be misurato (M7) contro un secondo calcolo, sugli acquisti della BPI Challenge 2019.

Dentro un DeliR acceso crea il processo reale della demo (``demo_acquisti.py``), le sue regole
e due proposte disegnate; le trasforma in scenari e le simula, con le stesse API del frontend.
Poi rifa' gli stessi conti senza DeliR e senza Prosimos: un simulatore di poche righe che
estrae le attese di ogni pratica e segue il disegno. Nella demo le persone bastano sempre e i
passi sono istantanei, quindi il tempo di una pratica e' solo quello del suo percorso.

I due calcoli usano numeri casuali diversi: si confrontano entro l'errore di campionamento.

    uv run python scripts/to_be_reference.py --api http://127.0.0.1:8010 --out docs/vpt/bench-bpic2019/to-be.json
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import uuid
from datetime import datetime
from pathlib import Path
from statistics import fmean, stdev
from xml.sax.saxutils import quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.bpmn.canvas_layout import apply_enterprise_layout  # noqa: E402
from backend.schemas.simulation import ScenarioTemplateResponse  # noqa: E402
from backend.simulation.draft_request import expected_request_body  # noqa: E402
from scripts import demo_acquisti as demo  # noqa: E402

CLIENT = "To-Be misurato (dati pubblici BPI 2019)"
#: Le stime del consulente su cio' che oggi non esiste.
OUTSIDE_TOLERANCE = 5
RULES = [
    {"id": "merce-prima-della-fattura", "rule": {"kind": "before", "step": demo.DELIVERY, "other": demo.BOOKED}},
    {"id": "merce-prima-del-pagamento", "rule": {"kind": "before", "step": demo.DELIVERY, "other": demo.PAID}},
    {"id": "ogni-fattura-registrata", "rule": {"kind": "must_happen", "step": demo.BOOKED}},
    {"id": "fattura-prima-del-pagamento", "rule": {"kind": "before", "step": demo.BOOKED, "other": demo.PAID}},
    {"id": "sblocco-poi-pagamento", "rule": {"kind": "after", "step": demo.UNBLOCKED, "other": demo.PAID}},
]
INDEPENDENT_CASES = 200_000
DAY = 86_400


def drawing(nodes: dict, flows: dict) -> str:
    lines = ['<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Defs" targetNamespace="http://delir.ai/demo">',
             '<bpmn:process id="AcquistoReale" name="Acquisto imballaggi, To-Be" isExecutable="false">']
    for node, (kind, name, definition) in nodes.items():
        label = f" name={quoteattr(name)}" if name else ""
        lines.append(f'<bpmn:{kind} id="{node}"{label}>' + (f"<bpmn:{definition}EventDefinition />" if definition else "") + f"</bpmn:{kind}>")
    for flow, (source, target, name) in flows.items():
        label = f" name={quoteattr(name)}" if name else ""
        lines.append(f'<bpmn:sequenceFlow id="{flow}"{label} sourceRef="{source}" targetRef="{target}" />')
    return apply_enterprise_layout("\n".join([*lines, "</bpmn:process></bpmn:definitions>"]))


def proposals() -> dict[str, tuple[str, str, list[dict]]]:
    """Titolo, disegno e stime su cio' che oggi non esiste."""
    nodes = {node: (kind, name, definition) for node, (kind, name, _x, _y, definition) in demo.NODES.items()}
    flows = dict(demo.FLOWS)

    automatic_nodes = {key: value for key, value in nodes.items() if key not in ("AttesaRegistrazione", "Bloccata")}
    automatic_nodes |= {"Controllo": ("serviceTask", "Controllo automatico", None), "Tolleranza": ("exclusiveGateway", "Entro tolleranza?", None)}
    automatic = {key: value for key, value in flows.items() if key not in ("f12", "f13", "f14", "f_libera", "f_bloccata")}
    automatic |= {
        "n1": ("Pronta", "Fattura", ""), "n2": ("Fattura", "Controllo", ""), "n3": ("Controllo", "Tolleranza", ""),
        "n_si": ("Tolleranza", "Unisci", "Sì"), "n_no": ("Tolleranza", "AttesaSblocco", "No"),
    }
    answers = [
        {"op": "set", "path": ["tasks", "Controllo"], "value": {"meanMinutes": 1, "distribution": "fixed", "resourceId": "ufficio", "assignmentSource": "manual"}},
        {"op": "set", "path": ["gateways", "Tolleranza"], "value": {"n_si": 100 - OUTSIDE_TOLERANCE, "n_no": OUTSIDE_TOLERANCE}},
    ]

    early = {key: value for key, value in flows.items() if key not in ("f5", "f9", "f12")}
    early |= {"n5": ("Consegna", "Pagabile", ""), "n9": ("Dividi", "AttesaRegistrazione", "")}
    early_nodes = {key: value for key, value in nodes.items() if key != "Pronta"}
    return {
        "automatic": ("Fattura registrata e controllata in automatico", drawing(automatic_nodes, automatic), answers),
        "early": ("Fattura registrata senza aspettare la merce", drawing(early_nodes, early), []),
    }


# Il secondo calcolo ------------------------------------------------------------


def draw_wait(wait: dict, dice: random.Random) -> float:
    """Un'attesa in giorni, dentro i limiti dello scenario."""
    average, deviation = wait["meanMinutes"] / 1440, wait["stdMinutes"] / 1440
    low, high = wait["minMinutes"] / 1440, wait["maxMinutes"] / 1440
    sigma2 = math.log(1 + (deviation / average) ** 2)
    while True:
        value = (dice.gauss(average, deviation) if wait["distribution"] == "norm"
                 else dice.lognormvariate(math.log(average) - sigma2 / 2, math.sqrt(sigma2)))
        if low <= value <= high:
            return value


def independent(draft: dict, which: str, seed: int = 2019) -> dict[str, float]:
    """Durata media in giorni e quota di pratiche che violano ogni regola, seguendo il disegno a mano."""
    dice = random.Random(seed)
    waits, blocked = draft["waits"], draft["gateways"]["Bloccata"]["f_bloccata"] / 100
    lengths: list[float] = []
    booked_before_goods = paid_before_goods = 0
    for _ in range(INDEPENDENT_CASES):
        goods, issued = draw_wait(waits["AttesaMerce"], dice), draw_wait(waits["AttesaEmissione"], dice)
        due = issued + draw_wait(waits["Scadenza"], dice)
        if which == "automatic":
            booked = max(goods, issued)
            ready = booked + 1 / 1440
            if dice.random() < OUTSIDE_TOLERANCE / 100:
                ready += draw_wait(waits["AttesaSblocco"], dice)
        else:
            booked = (issued if which == "early" else max(goods, issued)) + draw_wait(waits["AttesaRegistrazione"], dice)
            ready = booked + (draw_wait(waits["AttesaSblocco"], dice) if dice.random() < blocked else 0)
        paid = max(due, ready + draw_wait(waits["AttesaGiro"], dice))
        if which == "early":
            paid = max(paid, goods)
        booked_before_goods += booked < goods
        paid_before_goods += paid < goods
        lengths.append(paid)
    return {
        "days": fmean(lengths), "error": stdev(lengths) / math.sqrt(len(lengths)),
        "merce-prima-della-fattura": booked_before_goods / len(lengths), "merce-prima-del-pagamento": paid_before_goods / len(lengths),
        "ogni-fattura-registrata": 0.0, "fattura-prima-del-pagamento": 0.0, "sblocco-poi-pagamento": 0.0,
    }


# Il confronto ------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--tenant", default="local")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    delir = demo.Delir(args.api, args.tenant)

    cases = demo.first_times(demo.read_rows())
    split = datetime.fromisoformat(f"{demo.SPLIT}T00:00:00+00:00")
    created = {case: min(steps.values()) for case, steps in cases.items()}
    before = [case for case, start in created.items() if start < split]
    covered = (max(created[case] for case in before) - min(created[case] for case in before)).total_seconds() / DAY
    draft = demo.as_is_draft(demo.measure([cases[case] for case in before]), covered, len(before))

    client = delir.call("POST", "/clients", json={"name": CLIENT, "sector": "Manifattura"})
    project = delir.call("POST", "/projects", json={"client_id": client["id"], "name": "Acquisti: proposte misurate"})
    process = delir.process(project["id"], "Acquisto imballaggi", demo.real_process_bpmn())
    model_id, process_id = process["bpmn_model_id"], process["id"]
    delir.call("PUT", f"/processes/{process_id}/compliance-rules", json={"revision": 0, "rules": RULES})
    workspace = delir.call("PUT", f"/bpmn-models/{model_id}/simulation-scenarios/baseline", json={"name": "As-Is", "draft": draft, "seed": demo.SEED})

    drawn = proposals()
    for title, xml, answers in drawn.values():
        review = delir.call("GET", f"/processes/{process_id}/impact-review")
        action = delir.call("POST", f"/processes/{process_id}/impact-review/actions", json={
            "id": str(uuid.uuid4()), "node_id": "Fattura", "base_revision": review["base_revision"], "kind": "candidate",
            "title": title, "detail": title, "proposal_xml": xml,
        })
        workspace = delir.call("POST", f"/bpmn-models/{model_id}/simulation-scenarios", json={"name": title, "proposal_id": action["id"], "patch": answers})

    scenarios = dict(zip(("today", *drawn), [workspace["baseline"], *workspace["alternatives"]], strict=True))
    for scenario in scenarios.values():
        xml = (scenario["drawing"] or {}).get("bpmn_xml")
        template = ScenarioTemplateResponse.model_validate(delir.call("POST", f"/bpmn-models/{model_id}/simulation-template", json={"current_bpmn_xml": xml}))
        name = scenario["name"] if scenario["kind"] == "baseline" else f"{scenario['label']} · {scenario['name']}"
        delir.call("POST", f"/bpmn-models/{model_id}/simulation-runs", json={
            **expected_request_body(scenario["draft"], name, template), "seed": workspace["seed"], "current_bpmn_xml": xml,
            "workspace_scenario": {"id": scenario["id"], "revision": scenario["revision"], "baseline_revision": workspace["baseline"]["revision"]},
        })
    runs = delir.wait_runs(model_id, timeout=600)

    out: dict = {"process_id": process_id, "project_id": project["id"], "model_id": model_id, "scenarios": {}}
    own = {key: sorted((run for run in runs if run["request"]["workspace_scenario"]["id"] == scenario["id"]), key=lambda run: run["id"])
           for key, scenario in scenarios.items()}
    ok = True
    reference = {key: independent(draft, key) for key in scenarios}
    for key, scenario in scenarios.items():
        days = [run["summary"]["cycle"]["avg"] / DAY for run in own[key]]
        # Le ripetizioni hanno lo stesso seme ma simulano casi diversi: l'errore viene dalla loro dispersione.
        margin = 4 * math.hypot(stdev(days) / math.sqrt(len(days)), reference[key]["error"])
        row: dict = {"name": scenario["name"], "delir_days": fmean(days), "reference_days": reference[key]["days"], "margin": margin}
        row["equal"] = abs(row["delir_days"] - row["reference_days"]) <= margin
        if key != "today":
            asked = {"today_run_id": own["today"][0]["id"], "run_id": own[key][0]["id"]}
            rules = delir.call("GET", f"/bpmn-models/{model_id}/simulation-scenarios/{scenario['id']}/rules", params=asked)["rules"]
            row["rules"] = {}
            for rule in rules:
                share, expected = rule["proposed_violated"] / max(rule["proposed_cases"], 1), reference[key][rule["id"]]
                limit = 4 * math.sqrt(max(expected * (1 - expected), 1e-9) / max(rule["proposed_cases"], 1))
                equal = abs(share - expected) <= limit
                row["rules"][rule["id"]] = {"status": rule["status"], "delir": share, "reference": expected, "margin": limit, "equal": equal}
            row["equal"] = row["equal"] and all(rule["equal"] for rule in row["rules"].values())
        ok = ok and row["equal"]
        out["scenarios"][key] = row
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.out:
        args.out.write_text(json.dumps({"scenarios": out["scenarios"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
