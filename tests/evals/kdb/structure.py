"""Due BPMN a confronto, dimensione per dimensione, senza guardare gli id.

Le etichette si abbinano una a una con l'assegnamento ottimo sulla somiglianza
a radici di parola gia' usata da BEF4LLM. La soglia non e' scelta a occhio: e'
quella che ritrova meglio 71 abbinamenti letti a mano (`calibration.json`).

Un gateway non ha un nome affidabile, quindi si riconosce da dove sta: quali
attivita' lo precedono e quali lo seguono.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from tests.evals.bef4llm import Model, Node, optimal_assignment, semantic_label_similarity
from tests.evals.kdb.reading import SYNTHETIC
from tests.evals.kdb.scores import Counts, of_sets

MATCH_THRESHOLD = 0.3
GATEWAY_OVERLAP = 0.5
START, END = "\0inizio", "\0fine"
CALIBRATION = Path(__file__).with_name("calibration.json")


def match_names(mine: Mapping[str, str], theirs: Mapping[str, str], threshold: float = MATCH_THRESHOLD) -> dict[str, str]:
    """`mio id -> suo id`, uno a uno, somma massima delle somiglianze sopra soglia."""
    left, right = sorted(mine), sorted(theirs)
    scores = [[semantic_label_similarity(mine[a], theirs[b]) for b in right] for a in left]
    kept = [[score if score >= threshold else 0.0 for score in row] for row in scores]
    return {left[i]: right[j] for i, j in optimal_assignment(kept)}


def calibrate(threshold: float) -> Counts:
    """Gli abbinamenti ritrovati a questa soglia sulle coppie lette a mano."""
    total = Counts()
    for case in json.loads(CALIBRATION.read_text(encoding="utf-8"))["cases"]:
        human, reference = case["human"], case["reference"]
        found = match_names({n: n for n in human}, {n: n for n in reference}, threshold)
        sure = [(a, b) for a, b in found.items() if b not in case["ambiguous"].get(a, [])]
        right = sum(b in case["same"].get(a, []) for a, b in sure)
        total += Counts(right, len(sure), len(case["same"]))
    return total


def rename(model: Model, glossary: Mapping[str, str]) -> Model:
    """Lo stesso modello con le etichette tradotte; cio' che il glossario non ha resta com'e'."""
    nodes = {
        key: replace(node, name=glossary.get(node.name, node.name), lane=glossary.get(node.lane, node.lane))
        for key, node in model.nodes.items()
    }
    pools = {key: glossary.get(name, name) for key, name in model.pool_names.items()}
    return replace(model, nodes=nodes, pool_names=pools)


def match_activities(candidate: Model, reference: Model) -> dict[str, str]:
    return match_names(
        {node.id: node.name for node in candidate.activities}, {node.id: node.name for node in reference.activities}
    )


def _nearest(step: Mapping[str, list[str]], model: Model, start: str, border: str) -> frozenset[str]:
    """Le attivita' piu' vicine in una direzione, saltando gateway ed eventi; `border` se il processo finisce li'."""
    found: set[str] = set()
    seen = {start}
    stack = list(step[start])
    if not stack:
        found.add(border)
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        if model.nodes[current].is_activity:
            found.add(current)
        elif step[current]:
            stack.extend(step[current])
        else:
            found.add(border)
    return frozenset(found)


class Reading:
    """Un modello letto nei nomi del riferimento: chi non ha corrispondenza resta un estraneo."""

    def __init__(self, model: Model, names: Mapping[str, str]) -> None:
        self.model = model
        self.names = {START: START, END: END, **{n.id: names.get(n.id, f"?{n.id}") for n in model.activities}}
        self.forward = model.successors()
        self.backward: dict[str, list[str]] = {node: [] for node in model.nodes}
        for source, targets in self.forward.items():
            for target in targets:
                self.backward[target].append(source)

    def _name(self, nodes: frozenset[str]) -> frozenset[str]:
        return frozenset(self.names[node] for node in nodes)

    def after(self, node: str) -> frozenset[str]:
        return self._name(_nearest(self.forward, self.model, node, END))

    def before(self, node: str) -> frozenset[str]:
        return self._name(_nearest(self.backward, self.model, node, START))

    def follows(self) -> set[tuple[str, str]]:
        """Chi puo' venire subito dopo chi, inizio e fine compresi."""
        pairs = {(self.names[a.id], later) for a in self.model.activities for later in self.after(a.id)}
        return pairs | {(START, self.names[a.id]) for a in self.model.activities if START in self.before(a.id)}

    def gateways(self) -> list[tuple[str, str, frozenset[str], frozenset[str]]]:
        """(tipo, ruolo, chi lo precede, chi lo segue) per ogni gateway che divide o unisce."""
        found = []
        for node in self.model.gateways:
            if node.id.startswith(SYNTHETIC):
                continue
            around = self.before(node.id), self.after(node.id)
            if len(self.forward[node.id]) > 1:
                found.append((node.gateway_kind, "split", *around))
            if len(self.backward[node.id]) > 1:
                found.append((node.gateway_kind, "join", *around))
        return found

    def looping(self) -> set[str]:
        """Le attivita' che il processo puo' ripetere: quelle da cui si torna a se stesse."""
        found = set()
        for activity in self.model.activities:
            seen: set[str] = set()
            stack = list(self.forward[activity.id])
            while stack:
                node = stack.pop()
                if node not in seen:
                    seen.add(node)
                    stack.extend(self.forward[node])
            if activity.id in seen:
                found.add(self.names[activity.id])
        return found


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    return len(left & right) / len(left | right) if left | right else 1.0


def _match_gateways(mine: list[tuple], theirs: list[tuple], *, same_kind: bool) -> Counts:
    scores = []
    for kind, role, before, after in mine:
        row = []
        for other_kind, other_role, other_before, other_after in theirs:
            alike = role == other_role and (kind == other_kind or not same_kind)
            overlap = (_jaccard(before, other_before) + _jaccard(after, other_after)) / 2
            row.append(overlap if alike and overlap >= GATEWAY_OVERLAP else 0.0)
        scores.append(row)
    return Counts(len(optimal_assignment(scores)), len(mine), len(theirs))


def _lanes(model: Model, activities: Mapping[str, str], lanes: Mapping[str, str], known: set[str]) -> set[tuple[str, str]]:
    """Chi fa cosa. Un'attivita' di cui il riferimento non dice l'esecutore non da' ne' torto ne' ragione."""
    pairs = {(activities.get(n.id, f"?{n.id}"), lanes.get(n.lane, f"?{n.lane}")) for n in model.activities if n.lane}
    return {(activity, lane) for activity, lane in pairs if activity.startswith("?") or activity in known}


def _pool_flows(model: Model, pools: Mapping[str, str]) -> set[tuple[str, str]]:
    """Quali partecipanti si scrivono: il punto esatto dell'aggancio e' una scelta di disegno."""
    owner = {process: pool for pool, process in model.participants.items()}

    def pool(ref: str) -> str:
        node: Node | None = model.nodes.get(ref)
        found = owner.get(node.process, node.process) if node else ref
        return pools.get(found, f"?{found}")

    return {(pool(source), pool(target)) for source, target in model.message_flows}


def compare_structure(candidate: Model, reference: Model, dimensions: frozenset[str]) -> tuple[dict[str, Counts], dict[str, str]]:
    """I conteggi delle dimensioni annotate, e la corrispondenza fra attivita' che li regge."""
    matches = match_activities(candidate, reference)
    mine = Reading(candidate, matches)
    theirs = Reading(reference, {node.id: node.id for node in reference.activities})
    ours, wanted = mine.gateways(), theirs.gateways()
    choices = [[g for g in side if g[1] == "split" and g[0] != "AND"] for side in (ours, wanted)]
    lanes = match_names(
        {n.lane: n.lane for n in candidate.activities if n.lane}, {n.lane: n.lane for n in reference.activities if n.lane}
    )
    pools = match_names(candidate.pool_names, reference.pool_names)
    same = {node.id: node.id for node in reference.activities}
    assigned = {node.id for node in reference.activities if node.lane}
    reference_lanes = {n.lane: n.lane for n in reference.activities}
    counts = {
        "activity": Counts(len(matches), len(candidate.activities), len(reference.activities)),
        "control_flow": of_sets(mine.follows(), theirs.follows()),
        "gateway_role": _match_gateways(ours, wanted, same_kind=False),
        "gateway_type": _match_gateways(ours, wanted, same_kind=True),
        "decision": _match_gateways(*choices, same_kind=False),
        "loop": of_sets(mine.looping(), theirs.looping()),
        "lane": of_sets(_lanes(candidate, matches, lanes, assigned), _lanes(reference, same, reference_lanes, assigned)),
        "participant": Counts(len(pools), len(candidate.pool_names), len(reference.pool_names)),
        "message_flow": of_sets(_pool_flows(candidate, pools), _pool_flows(reference, {p: p for p in reference.pool_names})),
    }
    return {
        name: value
        for name, value in counts.items()
        if name in dimensions or (name.startswith("gateway_") and "gateway" in dimensions)
    }, matches
