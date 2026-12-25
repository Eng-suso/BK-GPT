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


def _redundant_gateways(model: Model) -> int:
    """Coppie di gateway in fila che uno solo direbbe: stesso tipo, stesso verso, nessun altro arco."""
    found = 0
    for source, target in model.sequence_flows:
        first, second = model.nodes[source], model.nodes[target]
        if first.is_gateway and first.tag == second.tag:
            both_join = len(model.outgoing(source)) == 1 and len(model.incoming(target)) > 1
            both_split = len(model.incoming(target)) == 1 and len(model.outgoing(source)) > 1
            found += (both_join and len(model.outgoing(target)) == 1) or (both_split and len(model.incoming(source)) == 1)
    return found


def bpmn_quality(xml: str) -> dict:
    issues = omg_xsd_issues(xml)
    behaviour = analyze_canvas_xml_behavior(xml)
    codes = Counter(item["code"] for item in behaviour["findings"])
    model = parse(xml)
    names = Counter(" ".join(node.name.casefold().split()) for node in model.activities if node.name)
    values = pragmatic_values(model)
    checked = behaviour["coverage"]["token_game_processes"] > 0 and not behaviour["coverage"]["token_game_skipped"]
    return {
        "omg_valid": not issues,
        "omg_issues": len(issues),
        "sound": (not behaviour["findings"]) if checked else None,
        "unreachable": codes["unreachable_node"],
        "dead_ends": codes["dead_end_node"],
        "deadlocks": codes["deadlock"],
        "livelocks": codes["no_option_to_complete"],
        "unsynchronized": codes["lack_of_synchronization"],
        "gateways": len(model.gateways),
        "gateways_1_1": sum(len(model.incoming(g.id)) <= 1 and len(model.outgoing(g.id)) <= 1 for g in model.gateways),
        "gateways_redundant": _redundant_gateways(model),
        "isolated": sum(
            not model.incoming(n.id) and not model.outgoing(n.id) and not n.attached_to for n in model.nodes.values()
        ),
        "duplicated_activities": sum(count - 1 for count in names.values()),
        "nodes": len(model.nodes),
        "cfc": round(float(values["cfc"]), 2),
        "q_syn": round(sum(s := list(syntactic_metrics(model).values())) / len(s), 4),
        "q_prag": round(sum(p := list(pragmatic_metrics(model).values())) / len(p), 4),
    }
