"""Due modelli BPMN sono lo stesso modello? Confronto strutturale, senza id ne' layout.

Conta cio' che un lettore di BPMN vede: il tipo di ogni nodo (un `userTask` non
e' un `task`, un gateway esclusivo non e' un parallelo), il nome, la
definizione degli eventi, il marcatore di loop, la corsia e il pool, i flussi
con la loro condizione e il default, i message flow, gli eventi di confine e
cio' a cui sono attaccati, gli oggetti dati.

I nodi senza nome (quasi tutti i gateway) non si possono appaiare per nome: si
etichettano con un raffinamento alla Weisfeiler-Lehman, cioe' con la propria
firma piu' quelle dei vicini, per alcuni giri. Due modelli sono uguali quando
hanno gli stessi multinsiemi di etichette di nodi e di flussi: la stessa forma
del grafo, non solo gli stessi nomi.
"""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
FLOW_NODE_SUFFIXES = ("Task", "Event", "Gateway")
FLOW_NODE_TYPES = {"task", "subProcess", "callActivity", "transaction", "adHocSubProcess"}
WL_ROUNDS = 3


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _norm(text: str | None) -> str:
    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", folded)).strip()


@dataclass
class Model:
    nodes: dict[str, tuple] = field(default_factory=dict)  # id -> firma
    flows: list[tuple[str, str, tuple]] = field(default_factory=list)  # (src, tgt, firma del flusso)
    message_flows: list[tuple[str, str]] = field(default_factory=list)
    attached: dict[str, str] = field(default_factory=dict)  # boundary -> host
    pools: Counter = field(default_factory=Counter)
    lanes: Counter = field(default_factory=Counter)
    data: Counter = field(default_factory=Counter)


def parse(xml: str) -> Model:
    root = ET.fromstring(xml.strip())
    model = Model()
    lane_of: dict[str, str] = {}
    for lane in root.iter(f"{{{BPMN}}}lane"):
        if lane.find(f"{{{BPMN}}}childLaneSet") is not None:
            continue
        model.lanes[_norm(lane.get("name"))] += 1
        for ref in lane.findall(f"{{{BPMN}}}flowNodeRef"):
            lane_of[(ref.text or "").strip()] = _norm(lane.get("name"))
    pool_of_process = {}
    for participant in root.iter(f"{{{BPMN}}}participant"):
        model.pools[(_norm(participant.get("name")), bool(participant.get("processRef")))] += 1
        if participant.get("processRef"):
            pool_of_process[participant.get("processRef")] = _norm(participant.get("name"))
    defaults: set[str] = set()
    for process in root.iter(f"{{{BPMN}}}process"):
        pool = pool_of_process.get(process.get("id"), "")
        for element in process.iter():
            kind = _local(element.tag)
            if "}" not in element.tag or not element.get("id"):
                continue
            if kind.endswith(FLOW_NODE_SUFFIXES) or kind in FLOW_NODE_TYPES:
                definitions = tuple(sorted(_local(child.tag) for child in element if _local(child.tag).endswith("EventDefinition")))
                loop = next((_local(child.tag) for child in element if _local(child.tag).endswith("LoopCharacteristics")), "")
                if loop == "multiInstanceLoopCharacteristics":
                    loop += ":seq" if element.get("isSequential") == "true" else ":par"
                extra = ("interrupting" if element.get("cancelActivity", "true") != "false" else "non_interrupting") if kind == "boundaryEvent" else ""
                model.nodes[element.get("id")] = (kind, _norm(element.get("name")), definitions, loop, extra, lane_of.get(element.get("id"), ""), pool)
                # Il flusso di default esiste solo per gateway esclusivi, inclusivi
                # e complessi (OMG BPMN 2.0, 10.5): su un parallelo e' un errore del
                # modello sorgente, e non si chiede al compilatore di copiarlo.
                if element.get("default") and kind in {"exclusiveGateway", "inclusiveGateway", "complexGateway"}:
                    defaults.add(element.get("default"))
                if kind == "boundaryEvent":
                    model.attached[element.get("id")] = element.get("attachedToRef") or ""
            elif kind in {"dataObjectReference", "dataStoreReference"}:
                model.data[(kind, _norm(element.get("name")))] += 1
        for flow in process.iter(f"{{{BPMN}}}sequenceFlow"):
            # La condizione di un flusso di default non conta: il default parte
            # quando nessun'altra vale (OMG BPMN 2.0, 10.5.1).
            is_default = flow.get("id") in defaults
            conditional = flow.find(f"{{{BPMN}}}conditionExpression") is not None and not is_default
            model.flows.append(
                (
                    flow.get("sourceRef") or "",
                    flow.get("targetRef") or "",
                    (_norm(flow.get("name")), conditional, is_default),
                )
            )
    for flow in root.iter(f"{{{BPMN}}}messageFlow"):
        model.message_flows.append((flow.get("sourceRef") or "", flow.get("targetRef") or ""))
    return model


def _labels(model: Model) -> dict[str, str]:
    """Etichette canoniche dei nodi: la firma, raffinata con quella dei vicini."""
    labels = {node: repr(signature) for node, signature in model.nodes.items()}
    out: dict[str, list] = {node: [] for node in model.nodes}
    into: dict[str, list] = {node: [] for node in model.nodes}
    for source, target, signature in model.flows:
        if source in out and target in into:
            out[source].append((target, signature))
            into[target].append((source, signature))
    for boundary, host in model.attached.items():
        if boundary in into and host in out:
            into[boundary].append((host, ("attached",)))
    for _ in range(WL_ROUNDS):
        labels = {
            node: repr(
                (
                    labels[node],
                    sorted((repr(sig), labels[other]) for other, sig in out[node]),
                    sorted((repr(sig), labels[other]) for other, sig in into[node]),
                )
            )
            for node in model.nodes
        }
    return labels


@dataclass(frozen=True)
class Comparison:
    equal: bool
    differences: list[str]
    node_types_expected: Counter
    node_types_produced: Counter


def compare_models(expected_xml: str, produced_xml: str) -> Comparison:
    expected, produced = parse(expected_xml), parse(produced_xml)
    differences: list[str] = []

    types_e = Counter(sig[0] for sig in expected.nodes.values())
    types_p = Counter(sig[0] for sig in produced.nodes.values())
    for kind in sorted(set(types_e) | set(types_p)):
        if types_e[kind] != types_p[kind]:
            differences.append(f"{kind}: atteso {types_e[kind]}, prodotto {types_p[kind]}")

    def named(model: Model) -> Counter:
        return Counter((sig[0], sig[1], sig[2], sig[3], sig[4]) for sig in model.nodes.values() if sig[1])

    for item, count in (named(expected) - named(produced)).items():
        differences.append(f"manca {item[0]} «{item[1]}»" + (f" {item[2]}" if item[2] else "") + (f" {item[3]}" if item[3] else "") + (f" x{count}" if count > 1 else ""))
    for item, count in (named(produced) - named(expected)).items():
        differences.append(f"in piu' {item[0]} «{item[1]}»" + (f" {item[2]}" if item[2] else "") + (f" {item[3]}" if item[3] else "") + (f" x{count}" if count > 1 else ""))

    lane_e = Counter((sig[0], sig[1], sig[5]) for sig in expected.nodes.values() if sig[1])
    lane_p = Counter((sig[0], sig[1], sig[5]) for sig in produced.nodes.values() if sig[1])
    for item in (lane_e - lane_p):
        if (item[0], item[1]) in {(k[0], k[1]) for k in lane_p}:
            differences.append(f"«{item[1]}» nella corsia sbagliata (attesa «{item[2]}»)")
    if expected.lanes != produced.lanes:
        differences.append(f"corsie: attese {sorted(expected.lanes)}, prodotte {sorted(produced.lanes)}")
    if expected.pools != produced.pools:
        differences.append(f"pool: attesi {sorted(expected.pools)}, prodotti {sorted(produced.pools)}")
    if len(expected.message_flows) != len(produced.message_flows):
        differences.append(f"message flow: attesi {len(expected.message_flows)}, prodotti {len(produced.message_flows)}")
    if expected.data != produced.data:
        differences.append(f"oggetti dati: attesi {sorted(expected.data)}, prodotti {sorted(produced.data)}")
    flows_e = Counter(sig for _, _, sig in expected.flows)
    flows_p = Counter(sig for _, _, sig in produced.flows)
    if sum(flows_e.values()) != sum(flows_p.values()):
        differences.append(f"flussi di sequenza: attesi {sum(flows_e.values())}, prodotti {sum(flows_p.values())}")
    for name, conditional, default in (flows_e - flows_p):
        if name or conditional or default:
            differences.append(f"manca un flusso «{name}»" + (" condizionato" if conditional else "") + (" di default" if default else ""))

    # La forma: gli stessi nodi collegati allo stesso modo.
    shape_e = Counter(_labels(expected).values())
    shape_p = Counter(_labels(produced).values())
    if not differences and shape_e != shape_p:
        differences.append(f"stessi elementi ma collegati diversamente ({sum((shape_e - shape_p).values())} nodi)")
    return Comparison(equal=not differences, differences=differences, node_types_expected=types_e, node_types_produced=types_p)
