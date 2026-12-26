"""Da un passaggio partono piu' strade, e nessuna fonte dice se se ne segue una o tutte.

Il miner dei racconti (``backend.eventlog.told``) non inventa scelte ne' paralleli. Qui l'algoritmo trova lo stesso
dubbio sul piano; il modello (``branching_judge``) rilegge le fonti, fa la domanda e capisce la risposta; l'algoritmo la
scrive nel disegno.

La risposta si puo' correggere: ``plan.told_ways`` tiene le strade com'erano raccontate, e ogni risposta riparte da li'.
Una decisione dichiarata non si chiede: le fonti l'hanno gia' raccontata.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from backend.agents.branching_judge import BranchingJudge, BranchingReading, Dividing
from backend.agents.plan_coherence import (
    _events_of,
    _known_start,
    _node_labels,
    _sequence_edges,
    _successors,
    _with_current_options,
    _without_unreached,
    reachable,
)
from backend.agents.verdicts import raise_if_not_open
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.memory.provenance import FoldedText
from backend.process_understanding import ProcessUnderstanding, ProcessUnknown, ProcessUnknownOption, unknown_question_id

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Branching:
    source: str
    #: Tutte le strade raccontate, nell'ordine del piano.
    ways: tuple[str, ...]
    #: Quelle a cui non si arriva anche passando da un'altra. Una fine conta solo se non c'e' altro.
    first: tuple[str, ...]
    #: Dove si torna indietro: apre un giro, non e' una strada fra le altre.
    back: tuple[str, ...]


def _branching(data: Mapping[str, Any], source: str) -> _Branching | None:
    successors, ends, labels = _successors(data), _events_of(data, "end"), _node_labels(data)
    onward = [way for way in dict.fromkeys(edge["target_id"] for edge in _sequence_edges(data) if edge["source_id"] == source) if way in labels]
    after = {way: reachable(successors, way) for way in onward}
    ways = [way for way in onward if source not in after[way]]
    if len(ways) < 2:
        return None
    going_on = [way for way in ways if way not in ends] or ways

    def comes_later(way: str) -> bool:
        # Due strade che portano una all'altra sono un giro solo: ci si entra dalla prima raccontata.
        return any(
            way in after[other] and (other not in after[way] or going_on.index(other) < going_on.index(way)) for other in going_on if other != way
        )

    return _Branching(source, tuple(ways), tuple(way for way in going_on if not comes_later(way)), tuple(way for way in onward if way not in ways))


def _question_text(name: str) -> str:
    # Il nome per primo: l'id della domanda ne tiene solo l'inizio.
    return f"«{name}»: che cosa succede dopo?"


def _askable(plan: ProcessUnderstanding, data: Mapping[str, Any]) -> dict[str, str]:
    """I passaggi di cui si puo' chiedere, per nome.

    Due con lo stesso nome no: chi risponde non saprebbe di quale si parla. Un evento solo se le frecce coprono tutto il
    piano: altrimenti il disegno segue i percorsi, e da un evento non fa partire strade diverse.
    """
    asked = {step["id"] for step in data["steps"]} | ({event["id"] for event in data["events"]} if plan_is_a_graph(plan) else set())
    names = {node: name for node, name in _node_labels(data).items() if node in asked}
    count = Counter(unknown_question_id(_question_text(name)) for name in names.values())
    return {name: node for node, name in names.items() if count[unknown_question_id(_question_text(name))] == 1}


def _listed(names: list[str]) -> str:
    return f"{', '.join(names[:-1])} e {names[-1]}" if len(names) > 1 else names[0]


def _options(labels: Mapping[str, str], one: _Branching, ends: set[str]) -> list[ProcessUnknownOption]:
    """Le risposte possibili in quel punto. Le parole valgono quando il modello non ne ha di sue."""
    # Se si va avanti in ogni caso, il processo non si chiude li'.
    closed = [f"«{labels[way]}»" for way in one.ways if way in ends and way not in one.first]
    gone = f" Il processo non si chiude con {_listed(closed)}." if closed else ""
    said: list[tuple[Dividing, str, str]] = [("one_only", "Se ne fa una sola", "Nel diagramma diventa una scelta: ogni caso segue una strada.")]
    if len(one.first) > 1:
        said += [
            ("together", "Si fanno tutte, nello stesso periodo", f"Nel diagramma le attività partono insieme e il processo le aspetta tutte.{gone}"),
            ("some", "Una o più, secondo il caso", "Nel diagramma ogni strada si segue solo quando serve."),
        ]
    else:
        said.append(("always", f"Si passa sempre a «{labels[one.first[0]]}»", f"Le attività restano in fila, senza una scelta.{gone}"))
    return [ProcessUnknownOption(label=label, implication=why, meaning=meaning) for meaning, label, why in said]


@dataclass(frozen=True, slots=True)
class _Point:
    """Un punto aperto, come lo legge il modello, e la domanda di riserva."""

    seen: dict[str, Any]
    asked: ProcessUnknown


def _open_points(plan: ProcessUnderstanding) -> dict[str, _Point]:
    data = plan.model_dump(mode="json")
    labels, ends = _node_labels(data), _events_of(data, "end")
    said = {(edge["source_id"], edge["target_id"]): edge for edge in _sequence_edges(data)}
    points: dict[str, _Point] = {}
    for name, source in _askable(plan, data).items():
        one = _branching(data, source)
        if one is None:
            continue
        conditions = {way: said[source, way].get("condition") or "" for way in one.ways}
        named = [f"«{labels[way]}»" + (f" ({conditions[way]})" if conditions[way] else "") for way in one.ways]
        options = _options(labels, one, ends)
        points[source] = _Point(
            seen={
                "id": source,
                "punto": name,
                "strade": [
                    {"nome": labels[way], "condizione": conditions[way], "e_una_fine": way in ends, "citazioni": said[source, way].get("source_evidence") or []}
                    for way in one.ways
                ],
                "ammesse": [{"dividing": option.meaning, "significa": option.label, "nel_diagramma": option.implication} for option in options],
            },
            asked=ProcessUnknown(
                question=_question_text(name),
                affects="Ordine dei passaggi",
                grounded_in=f"Le fonti fanno seguire a questo punto {_listed(named)}, ma non dicono chiaramente se è una scelta o si fanno tutte.",
                options=options,
                about=[name, *(labels[way] for way in one.ways)],
            ),
        )
    return points


def branching_questions(plan: ProcessUnderstanding) -> list[ProcessUnknown]:
    """Una domanda per ogni passaggio da cui partono piu' strade senza che una fonte dica come si dividono, senza modello."""
    return [] if plan.drawn_elsewhere else [point.asked for point in _open_points(plan).values()]


def read_branchings(plan: ProcessUnderstanding, source_text: str, judge: BranchingJudge | None) -> ProcessUnderstanding:
    """Il piano con le strade che una fonte spiega gia' divise, e una domanda per ognuna delle altre.

    Un modello gia' disegnato altrove sa come si divide, e non si interroga. Le domande superate cadono, le risposte
    restano. Senza modello, o se non risponde, le domande si fanno con parole fisse.
    """
    kept = [one for one in plan.unknowns if one.answer or not one.about]
    points = {} if plan.drawn_elsewhere else _open_points(plan)
    answered = {one.about[0] for one in kept if one.about}
    points = {source: point for source, point in points.items() if point.asked.about[0] not in answered}
    already = {tuple(one.about): one for one in plan.unknowns if one.about and not one.answer}
    taken = {one.question_id for one in kept}
    out = plan
    asked: list[ProcessUnknown] = []
    # Una domanda gia' scritta dal modello vale finche' le strade sono quelle: rispondere a una non fa rileggere le altre.
    written = {
        source: old for source, point in points.items()
        if (old := already.get(tuple(point.asked.about))) and old.question != point.asked.question
    }
    readings = _readings({source: point for source, point in points.items() if source not in written}, source_text, judge)
    sources = FoldedText(source_text)
    for source, point in points.items():
        reading = readings.get(source)
        allowed = {option.meaning for option in point.asked.options}
        if reading and reading.dividing and reading.dividing in allowed and reading.quotes and all(map(sources.locate, reading.quotes)):
            settled = settle_branching(out, point.asked.about[0], reading.dividing, quotes=reading.quotes)
            if settled is not None:
                out = settled
                continue
        question = written.get(source) or _in_its_words(point.asked, reading)
        if question.question_id in taken:
            question = point.asked
        taken.add(question.question_id)
        asked.append(question)
    out = out.model_copy(deep=True) if out is plan else out
    out.unknowns = [*kept, *asked]
    return out


def _readings(points: Mapping[str, _Point], source_text: str, judge: BranchingJudge | None) -> dict[str, BranchingReading]:
    if not points or judge is None:
        return {}
    try:
        read = judge.points({"fonti": source_text, "punti": [point.seen for point in points.values()]})
    except Exception as exc:  # noqa: BLE001 - la domanda si fa lo stesso, con parole fisse
        raise_if_not_open(exc)
        logger.warning("strade non lette dal modello", exc_info=True)
        return {}
    return {reading.point: reading for reading in read.readings}


def _in_its_words(asked: ProcessUnknown, reading: BranchingReading | None) -> ProcessUnknown:
    """La domanda con le parole del modello, se copre le stesse risposte."""
    if reading is None or not reading.question.strip():
        return asked
    said = {option.dividing: option for option in reading.options if option.label.strip()}
    if set(said) != {option.meaning for option in asked.options} or len({one.label.strip() for one in said.values()}) != len(said):
        return asked
    return asked.model_copy(update={
        "question": reading.question.strip(),
        "grounded_in": reading.grounded_in.strip() or asked.grounded_in,
        # Che cosa cambia nel diagramma lo dice chi lo disegna.
        "options": [option.model_copy(update={"label": said[option.meaning].label.strip()}) for option in asked.options],
    })


def apply_branching_answer(plan: ProcessUnderstanding, unknown: ProcessUnknown, judge: BranchingJudge | None) -> ProcessUnderstanding | None:
    """Il piano con le strade divise come ha risposto il consulente, scegliendo o a parole sue.

    Returns:
        Il piano nuovo, o ``None`` se la domanda e' un'altra, la risposta non sceglie, o il piano dice gia' cosi'.
    """
    answer = (unknown.answer or "").strip()
    if not unknown.about or not answer:
        return None
    dividing = next((option.meaning for option in unknown.options if option.label == answer), None)
    if dividing is None and judge is not None:
        try:
            dividing = judge.answer({
                "domanda": unknown.question,
                "contesto": unknown.grounded_in,
                "ammesse": [{"dividing": option.meaning, "significa": option.label} for option in unknown.options],
                "risposta": answer,
            }).dividing
        except Exception as exc:  # noqa: BLE001 - la risposta resta registrata
            raise_if_not_open(exc)
            logger.warning("risposta sulle strade non letta dal modello", exc_info=True)
    return settle_branching(plan, unknown.about[0], dividing) if dividing else None


def settled_by_consultant(plan: ProcessUnderstanding) -> set[str]:
    """Le decisioni del piano nate da una risposta del consulente."""
    return {one.id for one in plan.decisions if any(_is_own(one.id, source) for source in plan.told_ways)}


def settle_branching(plan: ProcessUnderstanding, about: str, dividing: str, *, quotes: Sequence[str] = ()) -> ProcessUnderstanding | None:
    """Il piano con le strade dopo quel passaggio divise cosi', anche se una risposta di prima diceva altro.

    Args:
        about: Il nome del passaggio.
        dividing: Il significato di una delle risposte possibili (`Dividing`).
        quotes: Le frasi della fonte che lo dicono. Nessuna quando l'ha detto il consulente.

    Returns:
        Il piano nuovo, o ``None`` se il passaggio non c'e', la risposta li' non vale, o il piano dice gia' cosi'.
    """
    from backend.agents.plan_consolidation import derive_path_order

    data = plan.model_dump(mode="json")
    source, before = _askable(plan, data).get(about), _shape(data)
    if source is None:
        return None
    data = _as_told(data, source)
    one, labels, ends = _branching(data, source), _node_labels(data), _events_of(data, "end")
    if one is None or dividing not in {option.meaning for option in _options(labels, one, ends)}:
        return None
    ways = one.ways if dividing == "one_only" else one.first
    if dividing == "some":
        ways = tuple(way for way in one.ways if way in one.first or way in ends)
    unsaid = set(one.ways) - set(ways)
    gone = [event for event in data["events"] if event["id"] in unsaid & ends]
    if not quotes:
        data.setdefault("told_ways", {})[source] = {
            "edges": [dict(edge) for edge in _sequence_edges(data) if edge["source_id"] == source], "events": gone,
        }
    data["flow_edges"] = [
        edge for edge in data["flow_edges"]
        if edge["kind"] != "sequence" or edge["source_id"] != source or edge["target_id"] not in unsaid
    ]
    _divide(data, one, ways, dividing, labels)
    if quotes:
        for decision in data["decisions"]:
            if _is_own(decision["id"], source):
                decision["source_evidence"] = list(dict.fromkeys([*(decision.get("source_evidence") or []), *quotes]))
    data = _without_unreached(data, unsaid & ends, ways[0])
    if _shape(data) == before:
        return None
    start_id = _known_start(data)
    ordered, *_ = derive_path_order(data, start_id=start_id, start_basis="agent" if start_id else "none")
    ordered["quality_report"] = None
    _leave_the_line(ordered, ways)
    return ProcessUnderstanding.model_validate(_with_current_options(ordered, start_id) if start_id else ordered)


def _leave_the_line(data: dict[str, Any], ways: tuple[str, ...]) -> None:
    """Nel percorso principale resta una strada sola: le altre partono dalla decisione, non vengono dopo la prima."""
    successors = _successors(data)
    aside = {node for way in ways[1:] for node in reachable(successors, way)} - reachable(successors, ways[0])
    data["main_success_path"] = _without(data.get("main_success_path") or [], aside)


def _shape(data: Mapping[str, Any]) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    return (
        {(edge["source_id"], edge["target_id"]) for edge in _sequence_edges(data)},
        {(one["id"], one["gateway_type"]) for one in data.get("decisions") or []},
    )


# --- come si scrive una risposta, e come si torna a prima ------------------------


def _split(source: str) -> str:
    return f"dopo_{source}"


def _redo(source: str) -> str:
    return f"rifare_{source}"


def _join(source: str) -> str:
    return f"riunione_{source}"


def _is_own(decision_id: str, source: str) -> bool:
    return decision_id in (_split(source), _redo(source), _join(source)) or decision_id.startswith(f"{_join(source)}.")


def _divide(data: dict[str, Any], one: _Branching, ways: tuple[str, ...], dividing: str, labels: Mapping[str, str]) -> None:
    """Mette fra il passaggio e le sue strade la divisione scelta dal consulente."""
    source, leaving = one.source, one.source
    name = f"«{labels[source]}»"
    if dividing == "one_only":
        events = {event["id"] for event in data["events"] if event["type"] == "intermediate"}
        # Fra due attese non sceglie nessuno: vale la prima che arriva.
        gateway = "event_based" if set((*ways, *one.back)) <= events else "exclusive"
        _gateway(data, _split(source), f"Dopo {name}", gateway, source, (*ways, *one.back), labels)
        return
    if one.back:
        _gateway(data, _redo(source), f"Serve rifare qualcosa dopo {name}?", "exclusive", source, one.back, labels)
        leaving = _redo(source)
    if len(ways) == 1:
        if one.back:
            _outgoing(data, source, leaving, ways, labels)
        return
    _gateway(data, _split(source), f"Dopo {name}", "parallel" if dividing == "together" else "inclusive", source, ways, labels, entered_from=leaving)
    _meet_again(data, source, [way for way in ways if way not in _events_of(data, "end")])


def _gateway(
    data: dict[str, Any], gateway_id: str, label: str, kind: str, source: str, ways: tuple[str, ...], labels: Mapping[str, str], *, entered_from: str = ""
) -> None:
    data["decisions"].append({"id": gateway_id, "label": label, "gateway_type": kind, "outcomes": [], "outcome_details": [], "source_evidence": []})
    _outgoing(data, source, gateway_id, ways, labels)
    _arrow(data, entered_from or source, gateway_id)
    if entered_from and entered_from != source:
        _outcome(data, entered_from, {"label": "No, si prosegue", "condition": None, "target_id": gateway_id})


def _outgoing(data: dict[str, Any], source: str, gateway_id: str, ways: tuple[str, ...], labels: Mapping[str, str]) -> None:
    """Le frecce verso quelle strade partono dal gateway, con le parole che avevano."""
    gateway = next(one for one in data["decisions"] if one["id"] == gateway_id)
    for edge in data["flow_edges"]:
        if edge["kind"] == "sequence" and edge["source_id"] == source and edge["target_id"] in ways:
            edge["source_id"] = gateway_id
            if gateway["gateway_type"] == "parallel":
                # I rami partono tutti: cio' che la fonte diceva non e' una condizione. Resta in `told_ways`.
                edge["label"], edge["condition"] = "", None
            _outcome(data, gateway_id, {**edge, "label": edge["condition"] or edge["label"] or labels[edge["target_id"]]})


def _outcome(data: dict[str, Any], gateway_id: str, edge: Mapping[str, Any]) -> None:
    gateway, quotes = next(one for one in data["decisions"] if one["id"] == gateway_id), edge.get("source_evidence") or []
    gateway["outcomes"].append(edge["label"])
    gateway["outcome_details"].append({
        "id": f"{gateway_id}_{edge['target_id']}", "label": edge["label"], "condition": edge["condition"], "target_ref": edge["target_id"], "source_evidence": quotes,
    })
    gateway["source_evidence"] = list(dict.fromkeys([*gateway["source_evidence"], *quotes]))


def _arrow(data: dict[str, Any], source: str, target: str) -> None:
    data["flow_edges"].append({"id": f"edge_{source}_{target}", "source_id": source, "target_id": target, "label": "", "condition": None, "kind": "sequence"})


def _meet_again(data: dict[str, Any], source: str, ways: list[str]) -> None:
    """Dove le strade si ritrovano, il lavoro le aspetta."""
    successors = _successors(data)
    after = [reachable(successors, way) for way in ways]
    common = [node for node in _node_labels(data) if len(ways) > 1 and all(node in one for one in after)]
    if not common:
        return
    meeting = max(common, key=lambda node: len(reachable(successors, node) & set(common)))
    later = reachable(successors, meeting)
    kind = next(one["gateway_type"] for one in data["decisions"] if one["id"] == _split(source))
    arriving = [
        [edge for edge in _sequence_edges(data) if edge["target_id"] == meeting and edge["source_id"] in reachable(successors, way, without=meeting) - later]
        for way in ways
    ]
    if any(one["id"] == meeting and one.get("role") == "join" and one["gateway_type"] == kind for one in data["decisions"]):
        return
    _joining(data, _join(source), kind, meeting)
    for place, edges in enumerate(arriving):
        into = _join(source)
        if len(edges) > 1:
            # Una strada che si divide per conto suo arriva una volta sola.
            into = f"{_join(source)}.{place}"
            _joining(data, into, "exclusive", _join(source))
        for edge in edges:
            edge["target_id"] = into


def _joining(data: dict[str, Any], gateway_id: str, kind: str, target: str) -> None:
    data["decisions"].append({"id": gateway_id, "label": "", "gateway_type": kind, "role": "join"})
    _arrow(data, gateway_id, target)


def _as_told(data: dict[str, Any], source: str) -> dict[str, Any]:
    """Il piano senza la risposta di prima: via i suoi gateway, tornano le strade e le parole raccontate."""
    own = {one["id"] for one in data["decisions"] if _is_own(one["id"], source)}
    leads = {edge["source_id"]: edge["target_id"] for edge in _sequence_edges(data) if edge["source_id"] in own}

    def beyond(node: str) -> str:
        while node.startswith(_join(source)) and node in own:
            node = leads[node]
        return node

    told = (data.get("told_ways") or {}).pop(source, {"edges": [], "events": []})
    words = {edge["id"]: edge for edge in told["edges"]}
    edges: list[dict[str, Any]] = []
    for edge in data["flow_edges"]:
        start, end = edge["source_id"], edge["target_id"]
        if start in own and start.startswith(_join(source)) or end in (own & {_split(source), _redo(source)}):
            continue
        said = {key: words[edge["id"]][key] for key in ("label", "condition")} if edge["id"] in words else {}
        edges.append({**edge, **said, "source_id": source if start in own else start, "target_id": beyond(end)})
    present, kept = {edge["id"] for edge in edges}, {*_node_labels(data), *(event["id"] for event in told["events"])}
    edges += [edge for edge in told["edges"] if edge["id"] not in present and edge["target_id"] in kept]
    return {
        **data,
        "events": [*data["events"], *(event for event in told["events"] if event["id"] not in _node_labels(data))],
        "decisions": [one for one in data["decisions"] if one["id"] not in own],
        "flow_edges": edges,
        **{key: _without(data.get(key) or [], own) for key in ("main_success_path", "sequence")},
    }


def _without(path: Iterable[str], own: set[str]) -> list[str]:
    return [node for node in path if node not in own]
