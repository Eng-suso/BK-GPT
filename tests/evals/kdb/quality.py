"""Il BPMN come oggetto: conforme, eseguibile, leggibile. Non serve un riferimento.

Conformita', solidita' e complessita' vengono dai controlli che il repo ha gia'
(`omg_conformance`, `xml_behavior`, BEF4LLM); qui si contano solo i difetti di
disegno che nessuno di quelli conta.
"""

from __future__ import annotations

from collections import Counter

from backend.bpmn.omg_conformance import omg_xsd_issues
from backend.bpmn.xml_behavior import analyze_canvas_xml_behavior
from tests.evals.bef4llm import Model, parse, pragmatic_metrics, pragmatic_values, syntactic_metrics
from tests.evals.kdb.reading import SYNTHETIC, levels, read_model


def _redundant_gateways(model: Model) -> int:
    """Coppie di gateway in fila che uno solo direbbe: stesso tipo, stesso verso, nessun altro arco."""
    found = 0
    for source, target in model.sequence_flows:
        first, second = model.nodes[source], model.nodes[target]
        if first.is_gateway and first.tag == second.tag and not target.startswith(SYNTHETIC):
            both_join = len(model.outgoing(source)) == 1 and len(model.incoming(target)) > 1
            both_split = len(model.incoming(target)) == 1 and len(model.outgoing(source)) > 1
            found += (both_join and len(model.outgoing(target)) == 1) or (both_split and len(model.incoming(source)) == 1)
    return found


def bpmn_quality(xml: str) -> dict:
    issues = omg_xsd_issues(xml)
    checks = [analyze_canvas_xml_behavior(level) for level in levels(xml)]
    codes = Counter(item["code"] for check in checks for item in check["findings"])
    outline = parse(xml)  # come lo legge BEF4LLM, per i suoi punteggi
    model = read_model(xml)
    gateways = [gateway for gateway in model.gateways if not gateway.id.startswith(SYNTHETIC)]
    names = Counter(" ".join(node.name.casefold().split()) for node in model.activities if node.name)
    values = pragmatic_values(outline)
    checked = checks[0]["coverage"]["token_game_processes"] and not any(c["coverage"]["token_game_skipped"] for c in checks)
    return {
        "omg_valid": not issues,
        "omg_issues": len(issues),
        "sound": (False if codes else True if checked else None),
        "unreachable": codes["unreachable_node"],
        "dead_ends": codes["dead_end_node"],
        "deadlocks": codes["deadlock"],
        "livelocks": codes["no_option_to_complete"],
        "unsynchronized": codes["lack_of_synchronization"],
        "gateways": len(gateways),
        "gateways_1_1": sum(len(model.incoming(g.id)) <= 1 and len(model.outgoing(g.id)) <= 1 for g in gateways),
        "gateways_redundant": _redundant_gateways(model),
        "isolated": sum(
            not model.incoming(n.id) and not model.outgoing(n.id) and not n.attached_to for n in model.nodes.values()
        ),
        "duplicated_activities": sum(count - 1 for count in names.values()),
        "nodes": sum(not key.startswith(SYNTHETIC) for key in model.nodes),
        "subprocesses": len(checks) - 1,
        "cfc": round(float(values["cfc"]), 2),
        "q_syn": round(sum(s := list(syntactic_metrics(outline).values())) / len(s), 4),
        "q_prag": round(sum(p := list(pragmatic_metrics(outline).values())) / len(p), 4),
    }
