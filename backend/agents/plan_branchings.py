"""Da un passaggio partono piu' strade, e nessuna fonte dice se se ne segue una o tutte.

Il miner dei racconti (``backend.eventlog.told``) non inventa scelte ne' paralleli. Qui lo stesso dubbio, letto sul
piano, diventa una domanda in parole di lavoro; la risposta scritta nel piano e' la prova che mancava.

Una decisione dichiarata non si chiede: le fonti l'hanno gia' raccontata.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from backend.agents.plan_coherence import (
    _events_of,
    _known_start,
    _node_labels,
    _sequence_edges,
    _successors,
    _without_unreached,
    reachable,
)
from backend.process_understanding import ProcessUnderstanding, ProcessUnknown, ProcessUnknownOption, unknown_question_id

ONLY_ONE = "Se ne fa una sola"
TOGETHER = "Si fanno tutte, nello stesso periodo"
SOME = "Una o più, secondo il caso"
_GATEWAYS = {ONLY_ONE: "exclusive", TOGETHER: "parallel", SOME: "inclusive"}


@dataclass(frozen=True, slots=True)
class _Branching:
    source: str
    #: Tutte le strade raccontate, nell'ordine del piano.
    ways: tuple[str, ...]
    #: Quelle a cui non si arriva anche passando da un'altra. Una fine conta solo se non c'e' altro.
    first: tuple[str, ...]


def _branchings(data: Mapping[str, Any]) -> Iterator[_Branching]:
    successors, ends = _successors(data), _events_of(data, "end")
    decisions = {decision["id"] for decision in data.get("decisions") or []}
    labels = _node_labels(data)
    for source in labels:
        if source in decisions:
            continue
        onward = dict.fromkeys(edge["target_id"] for edge in _sequence_edges(data) if edge["source_id"] == source)
        # Chi torna indietro apre un giro: non e' una strada fra le altre.
        ways = tuple(way for way in onward if way in labels and source not in reachable(successors, way))
        if len(ways) < 2:
            continue
        going_on = [way for way in ways if way not in ends] or list(ways)
        first = tuple(way for way in going_on if not any(way in reachable(successors, other) for other in going_on if other != way))
        yield _Branching(source, ways, first)


def _question_text(labels: Mapping[str, str], one: _Branching) -> str:
    # Il nome per primo: l'id della domanda ne tiene solo l'inizio.
    return f"«{labels[one.source]}»: che cosa succede dopo?"


def _always(labels: Mapping[str, str], one: _Branching) -> str:
    return f"Si passa sempre a «{labels[one.first[0]]}»"


def _listed(names: list[str]) -> str:
    return f"{', '.join(names[:-1])} e {names[-1]}" if len(names) > 1 else names[0]


def branching_questions(plan: ProcessUnderstanding) -> list[ProcessUnknown]:
    """Una domanda per ogni passaggio da cui partono piu' strade senza che una fonte dica come si dividono."""
    data = plan.model_dump(mode="json")
    labels = _node_labels(data)
    return [
        ProcessUnknown(
            question=_question_text(labels, one),
            affects="Ordine dei passaggi",
            grounded_in=(
                f"Le fonti fanno seguire a questo punto {_listed([f'«{labels[way]}»' for way in one.ways])},"
                " ma non dicono se se ne fa una sola o si fanno tutte."
            ),
            options=[ProcessUnknownOption(label=label, implication=why) for label, why in _answers(labels, one)],
        )
        for one in _branchings(data)
    ]


def _answers(labels: Mapping[str, str], one: _Branching) -> Iterator[tuple[str, str]]:
    yield ONLY_ONE, "Nel diagramma diventa una scelta: ogni caso segue una strada."
    if len(one.first) > 1:
        yield TOGETHER, "Nel diagramma le attività partono insieme e il processo le aspetta tutte."
        yield SOME, "Nel diagramma ogni strada si segue solo quando serve."
    else:
        yield _always(labels, one), "Le attività restano in fila, senza una scelta."


def settle_branching(plan: ProcessUnderstanding, question: str, answer: str) -> ProcessUnderstanding | None:
    """Il piano con le strade divise come dice la risposta.

    Returns:
        Il piano nuovo, o ``None`` quando la domanda non riguarda una diramazione aperta o la risposta non e' una delle
        alternative: un testo libero resta registrato e non si interpreta qui.
    """
    from backend.agents.plan_consolidation import derive_path_order

    data = plan.model_dump(mode="json")
    labels, asked, answer = _node_labels(data), unknown_question_id(question), answer.strip()
    one = next((one for one in _branchings(data) if unknown_question_id(_question_text(labels, one)) == asked), None)
    if one is None or answer not in {label for label, _ in _answers(labels, one)}:
        return None
    ways = one.ways if answer == ONLY_ONE else one.first
    unsaid = set(one.ways) - set(ways)
    data["flow_edges"] = [
        edge for edge in data["flow_edges"]
        if edge["kind"] != "sequence" or edge["source_id"] != one.source or edge["target_id"] not in unsaid
    ]
    if answer in _GATEWAYS:
        _divide(data, one.source, ways, _GATEWAYS[answer], labels)
    data = _without_unreached(data, unsaid & _events_of(data, "end"), ways[0])
    start_id = _known_start(data)
    ordered, *_ = derive_path_order(data, start_id=start_id, start_basis="agent" if start_id else "none")
    ordered["quality_report"] = None
    return ProcessUnderstanding.model_validate(ordered)


def _divide(data: dict[str, Any], source: str, ways: tuple[str, ...], gateway: str, labels: Mapping[str, str]) -> None:
    """Mette fra il passaggio e le sue strade la divisione scelta dal consulente."""
    decision, outcomes = f"dopo_{source}", []
    for edge in data["flow_edges"]:
        if edge["kind"] == "sequence" and edge["source_id"] == source and edge["target_id"] in ways:
            edge["source_id"] = decision
            said = edge.get("condition") or edge.get("label") or labels[edge["target_id"]]
            if gateway == "parallel":
                # I rami partono tutti: cio' che la fonte diceva non e' una condizione.
                edge["condition"], said = None, labels[edge["target_id"]]
            outcomes.append({
                "id": f"{decision}_{edge['target_id']}", "label": said, "condition": edge["condition"], "target_ref": edge["target_id"],
                "source_evidence": edge.get("source_evidence") or [],
            })
    data["decisions"].append({
        "id": decision, "label": f"Dopo «{labels[source]}»", "gateway_type": gateway,
        "outcomes": [outcome["label"] for outcome in outcomes], "outcome_details": outcomes,
    })
    data["flow_edges"].append({"id": f"edge_{decision}", "source_id": source, "target_id": decision, "label": "", "kind": "sequence"})
