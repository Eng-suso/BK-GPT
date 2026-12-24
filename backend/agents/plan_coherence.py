"""Il piano fuso torna a essere un processo solo.

Ogni fonte descrive il suo pezzo come se fosse l'intero processo: il suo titolo,
la sua azienda, il suo inizio, la sua fine. Sull'acquisto raccontato da quattro
fonti (2026-12-23) il piano prendeva titolo e perimetro dall'ultima letta,
disegnava un pool per voce, faceva partire frecce dalle fini e, dove due voci non
si agganciavano, incollava i passaggi in fila inventando i collegamenti. Il
consulente lo leggeva come una lista di difetti tecnici da risolvere lui.

Qui ogni regola e' aritmetica sul grafo che il piano dichiara, senza modello:

- lo stesso esito raccontato da due voci e' un'uscita sola del gateway;
- da una fine non parte niente: "se ne presenta una nuova" e' un altro caso;
- l'azienda e' un pool solo, con una corsia per chi lavora;
- un pezzo che nessuna fonte aggancia resta staccato, con il suo inizio e la sua
  fine, e diventa una domanda in parole di lavoro. La risposta lo aggancia.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import combinations, pairwise
from typing import Any

from backend.agents.plan_provenance import content_stems
from backend.process_understanding import (
    BpmnParticipantTopology,
    ProcessActor,
    ProcessParticipant,
    ProcessUnderstanding,
    unknown_question_id,
)

UNSTATED_START = "Inizio non indicato dalle fonti"
UNSTATED_END = "Fine non indicata dalle fonti"

RESUMES = "resumes_"
STAYS_APART = "Resta separata"

PlanData = dict[str, Any]


# --- il grafo dichiarato ------------------------------------------------------


def _node_labels(data: Mapping[str, Any]) -> dict[str, str]:
    return {
        entry["id"]: str(entry.get("label") or entry["id"])
        for key in ("events", "steps", "decisions")
        for entry in data.get(key) or []
        if entry.get("id")
    }


def _sequence_edges(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [edge for edge in data.get("flow_edges") or [] if edge.get("kind", "sequence") == "sequence"]


def _successors(data: Mapping[str, Any]) -> dict[str, set[str]]:
    successors: dict[str, set[str]] = {}
    for edge in _sequence_edges(data):
        successors.setdefault(edge["source_id"], set()).add(edge["target_id"])
    for decision in data.get("decisions") or []:
        for outcome in decision.get("outcome_details") or []:
            if outcome.get("target_ref"):
                successors.setdefault(decision["id"], set()).add(outcome["target_ref"])
    return successors


def _reachable(successors: Mapping[str, set[str]], start: str, *, without: str | None = None) -> set[str]:
    """Cio' che si raggiunge da `start`, senza passare da `without`."""
    seen = {start}
    frontier = [start]
    while frontier:
        for target in successors.get(frontier.pop(), ()):
            if target not in seen and target != without:
                seen.add(target)
                frontier.append(target)
    return seen


def _events_of(data: Mapping[str, Any], kind: str) -> set[str]:
    return {event["id"] for event in data.get("events") or [] if event.get("type") == kind}


def closing_steps(data: Mapping[str, Any], end_id: str) -> list[str]:
    """Cio' che porta a questa fine, in ordine di piano; niente se non e' una fine."""
    if end_id not in _events_of(data, "end"):
        return []
    return list(dict.fromkeys(edge["source_id"] for edge in _sequence_edges(data) if edge["target_id"] == end_id))


def closing_step(data: Mapping[str, Any], end_id: str) -> str | None:
    """Il passaggio che porta a questa fine, quando e' uno solo.

    Una fine raggiunta da una decisione e' un esito ("respinta"): il lavoro li'
    si ferma, e nessun'altra voce lo puo' riprendere.
    """
    before = {edge["source_id"] for edge in _sequence_edges(data) if edge["target_id"] == end_id}
    steps = {step["id"] for step in data.get("steps") or []}
    return next(iter(before)) if len(before) == 1 and before <= steps else None


def own_messages_are_steps(data: PlanData) -> PlanData:
    """Un avviso fra due ruoli della stessa azienda e' il seguito del lavoro, non un messaggio.

    "Il magazzino mi avvisa, io ritiro il pezzo": come flusso di messaggi il
    ritiro resterebbe senza inizio. Lo stesso vale per un'attesa ("la registro, e
    alla scadenza la pago"). Resta un messaggio cio' che va o viene da fuori, e
    cio' che affianca un seguito gia' raccontato. La risposta che si aspetta da
    fuori ("mando l'ordine e aspetto la conferma") e' il seguito di chi ha scritto.
    """
    outside = {actor["id"] for actor in data.get("actors") or [] if actor.get("kind") == "external_party"}
    performers = {
        entry["id"]: set(entry.get("actor_ids") or [])
        for key in ("events", "steps", "decisions")
        for entry in data.get(key) or []
    }
    sources = {edge["source_id"] for edge in _sequence_edges(data)}
    targets = {edge["target_id"] for edge in _sequence_edges(data)}

    steps = {step["id"] for step in data.get("steps") or []}
    waits = {event["id"] for event in data.get("events") or [] if event.get("type") not in {"start", "end"}}

    def ours(edge: Mapping[str, Any]) -> bool:
        ends = (edge["source_id"], edge["target_id"])
        answer = ends[0] in steps - sources and ends[1] in waits - targets and not performers[ends[0]] & outside
        return (
            edge.get("kind") in {"message", "temporal"}
            and (answer or all(node in performers and not performers[node] & outside for node in ends))
            and (ends[0] not in sources or ends[1] not in targets)
        )

    return {
        **data,
        "flow_edges": [
            {**edge, "kind": "sequence"} if ours(edge) else edge for edge in data.get("flow_edges") or []
        ],
    }


def decisions_follow_their_step(data: PlanData) -> PlanData:
    """Una decisione che nessuna freccia raggiunge sta dopo il passaggio che ne ha gia' le uscite.

    "La verifico: se e' completa va avanti, se no la rimando" puo' arrivare come
    un passaggio con due uscite e, accanto, la decisione con le stesse due.
    Lasciate cosi', la scelta comparirebbe due volte e una non avrebbe un prima.
    """
    successors = _successors(data)
    reached = {target for targets in successors.values() for target in targets}
    steps = {step["id"] for step in data.get("steps") or []}
    moved: dict[str, str] = {}
    for decision in data.get("decisions") or []:
        ways = successors.get(decision["id"], set())
        if decision["id"] in reached or len(ways) < 2:
            continue
        owners = [step for step in steps if ways <= successors.get(step, set())]
        if len(owners) == 1 and owners[0] not in moved:
            moved[owners[0]] = decision["id"]
    if not moved:
        return data
    edges = [
        edge
        for edge in data["flow_edges"]
        if edge.get("kind", "sequence") != "sequence"
        or edge["source_id"] not in moved
        or edge["target_id"] not in successors[moved[edge["source_id"]]]
    ]
    edges += [
        {"id": f"decides_{step}_{decision}", "source_id": step, "target_id": decision, "label": "", "kind": "sequence"}
        for step, decision in moved.items()
    ]
    # Le uscite che la decisione dice solo negli esiti diventano frecce sue.
    drawn = {(edge["source_id"], edge["target_id"]) for edge in edges}
    edges += [
        {
            "id": f"outcome_{decision['id']}_{outcome['target_ref']}",
            "source_id": decision["id"],
            "target_id": outcome["target_ref"],
            "label": outcome["label"],
            "kind": "sequence",
        }
        for decision in data["decisions"]
        if decision["id"] in moved.values()
        for outcome in decision["outcome_details"]
        if outcome.get("target_ref") and (decision["id"], outcome["target_ref"]) not in drawn
    ]
    return {**data, "flow_edges": edges}


def voices_go_on(data: PlanData) -> PlanData:
    """Dove una voce si ferma e un'altra prosegue, il processo prosegue.

    "La mando ad Acquisti, e per me e' finita": se dopo lo stesso passaggio un
    altro racconta cosa succede, quella fine era della voce, non del processo.
    """
    ends = _events_of(data, "end")
    decisions = {decision["id"] for decision in data.get("decisions") or []}
    successors = _successors(data)
    stops = {
        (node, end): min(targets - ends)
        for node, targets in successors.items()
        if node not in decisions and targets - ends
        for end in targets & ends
    }
    if not stops:
        return data
    out = {
        **data,
        "flow_edges": [
            edge for edge in data["flow_edges"] if (edge["source_id"], edge["target_id"]) not in stops
        ],
    }
    for (_node, end), onward in stops.items():
        out = _without_unreached(out, {end}, onward)
    return out


def waits_are_not_branches(data: PlanData) -> PlanData:
    """Dopo lo stesso passaggio una voce dice "aspetto l'email" e l'altra no: e' una strada sola.

    Un passaggio che va sia a un'attesa sia al punto a cui l'attesa porta
    disegnerebbe due percorsi in parallelo: resta quello che racconta l'attesa.
    """
    steps = {step["id"] for step in data.get("steps") or []}
    events = {event["id"] for event in data.get("events") or []}
    successors = _successors(data)
    direct = {
        (step, onward)
        for step in steps
        for wait in successors.get(step, set()) & events
        for onward in successors.get(step, set())
        if successors.get(wait) == {onward}
    }
    if not direct:
        return data
    return {
        **data,
        "flow_edges": [
            edge for edge in data["flow_edges"] if (edge["source_id"], edge["target_id"]) not in direct
        ],
    }


# --- esiti raccontati due volte -------------------------------------------------


def _folded(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _outcome_groups(decision: Mapping[str, Any], declared: Iterable[Iterable[str]]) -> list[set[str]]:
    """Gli esiti della decisione, ognuno con tutti i nomi che le voci gli danno."""
    groups = [{_folded(name) for name in group} for group in declared]
    named = set().union(*groups) if groups else set()
    return groups + [
        {_folded(item["label"])} for item in decision["outcome_details"] if _folded(item["label"]) not in named
    ]


def _same_answers(one: Mapping[str, Any], other: Mapping[str, Any]) -> list[list[str]]:
    """Gli esiti che le due decisioni hanno in comune; niente se non bastano a dirle uguali.

    "Approvata" e "Richiesta approvata" sono la stessa risposta, "Approvata" e "Non
    approvata" no. Una parola che sta in tutte le risposte ("richiesta") non ne
    distingue nessuna, e non conta. Fra due scelte a due vie, riconosciuta una
    risposta l'altra e' quella che resta.
    """
    left = [str(item["label"]) for item in one["outcome_details"]]
    right = [str(item["label"]) for item in other["outcome_details"]]

    def denied(label: str) -> bool:
        return bool({"no", "non"} & set(re.findall(r"\w+", label.casefold())))

    def telling(labels: list[str]) -> dict[str, set[str]]:
        stems = {label: content_stems(label) for label in labels}
        shared = set.intersection(*stems.values()) if len(stems) > 1 else set()
        return {label: own - shared for label, own in stems.items()}

    ours, theirs = telling(left), telling(right)
    pairs: list[list[str]] = []
    for label in left:
        match = next(
            (
                name
                for name in right
                if name not in {pair[1] for pair in pairs}
                and denied(name) == denied(label)
                and theirs[name] & ours[label]
            ),
            None,
        )
        if match is not None:
            pairs.append([label, match])
    if len(pairs) == 1 and len(left) == len(right) == 2:
        pairs.append([next(name for name in left if name != pairs[0][0]), next(name for name in right if name != pairs[0][1])])
    return pairs if len(pairs) == len(left) == len(right) else []


def decisions_told_twice(
    data: PlanData, same_outcomes: Mapping[str, list[list[str]]]
) -> list[tuple[str, str, list[list[str]]]]:
    """Le decisioni a cui due strade che partono dallo stesso punto portano, con le stesse risposte.

    Lo stesso punto e' un esito gia' riconosciuto in due voci, o un passaggio che
    ognuna fa proseguire a modo suo. Senza scelte in mezzo, sono la stessa scelta.
    """
    decisions = {decision["id"]: decision for decision in data.get("decisions") or []}
    successors = _successors(data)
    forks = [successors.get(step["id"], set()) for step in data.get("steps") or []]
    for decision_id, declared in same_outcomes.items():
        if decision_id not in decisions:
            continue
        details = decisions[decision_id]["outcome_details"]
        forks += [
            {item["target_ref"] for item in details if item.get("target_ref") and _folded(item["label"]) in names}
            for names in _outcome_groups(decisions[decision_id], declared)
        ]
    for fork in forks:
        reached = sorted({_until_a_choice(data, target)[-1] for target in fork} & set(decisions))
        for one, other in combinations(reached, 2):
            pairs = _same_answers(decisions[one], decisions[other])
            if pairs:
                return [(one, other, pairs)]
    return []


def steps_before_one_decision(
    data: PlanData, decided: Iterable[str], role_of: Mapping[str, str]
) -> list[tuple[str, str]]:
    """I passaggi dello stesso ruolo che due voci mettono prima della stessa decisione.

    Subito prima, bastano il ruolo e il punto: "verifico codice e importo" e
    "controllo che sia completa". Piu' indietro sulla stessa strada devono anche
    chiamarsi allo stesso modo: una voce racconta l'attesa della risposta, l'altra no.
    """
    successors = _successors(data)
    roles = {
        step["id"]: {role_of.get(actor, actor) for actor in step.get("actor_ids") or []} for step in data.get("steps") or []
    }
    stems = {step["id"]: content_stems(str(step.get("label") or "")) for step in data.get("steps") or []}
    pairs: list[tuple[str, str]] = []
    for decision_id in decided:
        before = sorted(step for step in roles if _until_a_choice(data, step)[-1] == decision_id)
        for one, other in combinations(before, 2):
            next_to_it = successors.get(one) == successors.get(other) == {decision_id}
            if roles[one] & roles[other] and (next_to_it or stems[one] and stems[one] == stems[other]):
                pairs.append((one, other))
    return pairs


def merge_told_twice(
    data: PlanData, same_outcomes: Mapping[str, list[list[str]]], voices: Mapping[str, set[str]] | None = None
) -> PlanData:
    """Un esito detto da due voci diventa un'uscita sola della decisione.

    Le due voci possono portarlo in due punti diversi: chi non vede l'ordine
    racconta "approvata, poi arriva la merce". Resta la destinazione da cui si
    arriva anche all'altra, cioe' quella di chi racconta i passaggi in mezzo. Se
    nessuna precede l'altra le voci non concordano su cosa succede dopo: restano
    tutte e due, perche' scegliere butterebbe via il racconto di una.

    Args:
        data: Il piano fuso.
        same_outcomes: Per ogni decisione unificata, i gruppi di nomi con cui le
            voci chiamano lo stesso esito. Un nome uguale vale da solo.
        voices: Per ogni passaggio o evento, le voci che lo raccontano.
    """
    out: PlanData = json.loads(json.dumps(data))
    for decision_id, declared in same_outcomes.items():
        decision = next((item for item in out.get("decisions") or [] if item["id"] == decision_id), None)
        if decision is None:
            continue
        for group in _outcome_groups(decision, declared):
            out = _one_way_out(out, decision_id, group, voices or {})
    return out


def _one_way_out(data: PlanData, decision_id: str, names: set[str], voices: Mapping[str, set[str]]) -> PlanData:
    decision = next(item for item in data["decisions"] if item["id"] == decision_id)
    members = [item for item in decision["outcome_details"] if _folded(item["label"]) in names]
    # Una freccia e' di questo esito se ne porta il nome, o se va dove l'esito
    # dice di andare: "La richiesta e' approvata e torna a me" non lo ripete.
    own = {item.get("target_ref") for item in members}
    own -= {item.get("target_ref") for item in decision["outcome_details"] if item not in members}
    exits = [
        edge
        for edge in _sequence_edges(data)
        if edge["source_id"] == decision_id
        and (names & {_folded(edge.get("label")), _folded(edge.get("condition"))} or edge["target_id"] in own)
    ]
    targets = list(
        dict.fromkeys(
            target
            for target in [*(item.get("target_ref") for item in members), *(edge["target_id"] for edge in exits)]
            if target
        )
    )
    if not members or (len(members) < 2 and len(targets) < 2):
        return data
    kept = dict(members[0])
    dropped: set[str] = set()
    if targets:
        successors = _successors(data)
        reach = {target: _reachable(successors, target, without=decision_id) for target in targets}
        ends = _events_of(data, "end")
        chosen = targets[0] if set(targets) <= ends else next((t for t in targets if set(targets) <= reach[t]), None)
        if chosen is None and len(targets) == 2:
            joined = _skipped_by_one_voice(data, decision_id, targets, reach, voices)
            if joined is None:
                chosen, joined = _told_by_the_other(data, decision_id, targets, reach)
            if joined is not None:
                return _one_way_out(joined, decision_id, names, voices)
        if chosen is None:
            return data
        dropped = set(targets) - {chosen}
        told = next((item for item in members if item.get("target_ref") == chosen), members[0])
        kept = {**told, "target_ref": chosen}
    others = {_folded(item["label"]) for item in members} - {_folded(kept["label"])}
    decision["outcome_details"] = [
        kept if item is members[0] else item
        for item in decision["outcome_details"]
        if item is members[0] or item not in members
    ]
    decision["outcomes"] = [name for name in decision.get("outcomes") or [] if _folded(name) not in others]
    data["flow_edges"] = [
        edge
        for edge in data["flow_edges"]
        if not (edge["source_id"] == decision_id and edge["target_id"] in dropped and edge in exits)
    ]
    events = {event["id"] for event in data["events"] if event["type"] != "start"}
    return _without_unreached(data, dropped & events, kept.get("target_ref") or "")


def _told_by_the_other(
    data: PlanData, decision_id: str, targets: list[str], reach: Mapping[str, set[str]]
) -> tuple[str | None, PlanData | None]:
    """Fra due seguiti dello stesso esito, quello che comprende anche l'altro.

    Le voci non si contraddicono quando una delle due vede solo la sua parte:

    - chi aspetta vede un'attesa, e l'altro racconta il lavoro che c'e' dietro:
      vale il lavoro, se porta dove l'attesa finiva;
    - chi rimanda indietro la richiesta si ferma li', e l'altro racconta come la
      integra: i due pezzi vanno in fila;
    - chi viene respinto ricomincia da capo, e l'altro dice che la richiesta si
      chiude: ricominciare e' un caso nuovo, e resta scritto come regola;
    - chi la inoltra e chi la valuta raccontano due passaggi dello stesso tratto,
      e arrivano allo stesso punto: vanno in fila, prima chi aveva gia' il lavoro.

    Returns:
        Il seguito che vale, oppure il piano con i due pezzi messi in fila.
    """
    from backend.agents.plan_consolidation import rewrite_references

    successors = _successors(data)
    events = {event["id"] for event in data["events"]}
    upstream = {node for node in successors if decision_id in _reachable(successors, node)}
    for one, other in (targets, targets[::-1]):
        after = successors.get(one, set())
        if one in events and after and after <= reach[other]:
            return other, None
        last = _dead_end(data, one)
        if last is None or _events_of(data, "end") & {other}:
            continue
        step, end = last
        if other not in upstream and successors.get(_until_a_choice(data, other)[-1]):
            # Dopo `other` c'e' ancora da scegliere: metterlo dopo la fine di `one`
            # direbbe che il lavoro comincia quando e' gia' finito.
            continue
        if other in upstream and _before(successors, other, decision_id):
            labels = _node_labels(data)
            rule = f"Dopo «{labels[end or step]}» si può ricominciare da «{labels[other]}»: è un caso nuovo."
            data["business_rules"] = list(dict.fromkeys([*(data.get("business_rules") or []), rule]))
            return one, None
        why = next(
            (edge.get("label") or "" for edge in _sequence_edges(data) if (edge["source_id"], edge["target_id"]) == (decision_id, other)),
            "",
        )
        joined = {
            **data,
            "events": [event for event in data["events"] if event["id"] != end],
            "flow_edges": [
                *(edge for edge in data["flow_edges"] if end is None or edge["target_id"] != end),
                {"id": f"joined_{step}_{other}", "source_id": step, "target_id": other, "label": why, "kind": "sequence"},
            ],
        }
        return None, rewrite_references(joined, {end: other}, {}) if end else joined
    return None, _in_a_row(data, decision_id, targets)


def _skipped_by_one_voice(
    data: PlanData,
    decision_id: str,
    targets: list[str],
    reach: Mapping[str, set[str]],
    voices: Mapping[str, set[str]],
) -> PlanData | None:
    """ "Approvata, poi arriva la merce": in mezzo c'e' l'ordine, che racconta chi lo emette.

    Il salto riprende dove l'altra voce si ferma: nel punto in cui il lavoro arriva
    a chi compie il primo passaggio dopo il salto, o nell'unico in cui si ferma chi
    racconta. Cio' che il salto dice prima, come l'email con l'esito, resta prima.
    """
    from backend.agents.plan_consolidation import rewrite_references

    successors, ends = _successors(data), _events_of(data, "end")
    actors = {step["id"]: set(step.get("actor_ids") or []) for step in data.get("steps") or []}
    performers = {event["id"]: set(event.get("actor_ids") or []) for event in data["events"]}
    for leap, told in (targets, targets[::-1]):
        road = _until_a_choice(data, leap)
        first = next((index for index, node in enumerate(road) if node in actors), None)
        if first is None or _dead_end(data, leap) is None or _dead_end(data, told) is not None:
            continue
        # "Arriva la merce" e' di chi la riceve; l'email con l'esito e' di chi la manda o la aspetta.
        begins = first
        while begins and (not performers[road[begins - 1]] or performers[road[begins - 1]] & actors[road[first]]):
            begins -= 1
        before, landing = road[:begins], road[begins]
        # Dove si ferma il racconto piu' lungo: un passaggio senza seguito, o la sua fine.
        stops = {
            node: next(iter(after), None)
            for node in sorted(reach[told] - ends)
            if len(after := successors.get(node, set())) == 0 or (after <= ends and len(after) == 1)
        }
        same_hands = [node for node in stops if actors.get(node, set()) & actors[road[first]]]
        same_voice = [node for node in stops if voices.get(node, set()) & voices.get(told, set())]
        resumes = next((found for found in (same_hands, same_voice, list(stops)) if len(found) == 1), [])
        if len(resumes) != 1:
            continue
        last, end = resumes[0], stops[resumes[0]]
        # La fine resta se ci arriva anche un'altra strada, ma non con il nome di questa.
        shared = end is not None and len(closing_steps(data, end)) > 1
        gone = None if shared else end
        links = [(last, landing)]
        if before:
            links.append((before[-1], told))
        joined = {
            **data,
            "events": [
                {**event, "label": UNSTATED_END} if shared and event["id"] == end else event
                for event in data["events"]
                if event["id"] != gone
            ],
            "flow_edges": [
                *(
                    edge
                    for edge in data["flow_edges"]
                    if (edge["source_id"], edge["target_id"]) != (last, end)
                    and edge["target_id"] != (gone or "")
                    and (not before or (edge["source_id"], edge["target_id"]) not in {(before[-1], landing), (decision_id, told)})
                ),
                *(
                    {"id": f"{RESUMES}{source}_{target}", "source_id": source, "target_id": target, "label": "", "kind": "sequence"}
                    for source, target in links
                ),
            ],
        }
        if before:
            joined["decisions"] = [
                {
                    **item,
                    "outcome_details": [
                        {**outcome, "target_ref": leap} if outcome.get("target_ref") == told else outcome
                        for outcome in item["outcome_details"]
                    ],
                }
                if item["id"] == decision_id
                else item
                for item in data["decisions"]
            ]
        return rewrite_references(joined, {gone: landing}, {}) if gone else joined
    return None


def _in_a_row(data: PlanData, decision_id: str, targets: list[str]) -> PlanData | None:
    """I due tratti in fila, quando sono strade senza scelte che arrivano allo stesso punto."""
    paths = [_until_a_choice(data, target) for target in targets]
    meeting = next((node for node in paths[0] if node in paths[1]), None)
    if meeting is None or meeting in targets:
        return None
    ways = [path[: path.index(meeting)] for path in paths]
    actors = {step["id"]: set(step.get("actor_ids") or []) for step in data.get("steps") or []}
    before = {
        actor
        for edge in _sequence_edges(data)
        if edge["target_id"] == decision_id
        for actor in actors.get(edge["source_id"], set())
    }
    holds = [bool(before & actors.get(way[0], set())) for way in ways]
    if holds[0] == holds[1]:
        return None
    first, then = ways if holds[0] else ways[::-1]
    why = next(edge.get("label") or "" for edge in _sequence_edges(data) if (edge["source_id"], edge["target_id"]) == (decision_id, then[0]))
    return {
        **data,
        "flow_edges": [
            {**edge, "target_id": then[0], "label": why}
            if edge["kind"] == "sequence" and (edge["source_id"], edge["target_id"]) == (first[-1], meeting)
            else edge
            for edge in data["flow_edges"]
        ],
    }


def _until_a_choice(data: PlanData, node: str) -> list[str]:
    """`node` e cio' che lo segue finche' la strada e' una sola, prima scelta compresa."""
    successors = _successors(data)
    decisions = {decision["id"] for decision in data.get("decisions") or []}
    path = [node]
    while path[-1] not in decisions and len(after := successors.get(path[-1], set())) == 1:
        following = next(iter(after))
        if following in path:
            break
        path.append(following)
    return path


def _before(successors: Mapping[str, set[str]], node: str, decision_id: str) -> bool:
    """`node` viene prima della decisione anche senza passare da un suo esito."""
    others = {target for source, targets in successors.items() if source != decision_id for target in targets}
    return node in others


def _dead_end(data: PlanData, node: str) -> tuple[str, str | None] | None:
    """Il passaggio in cui la strada di `node` si ferma senza altre scelte, e la sua fine se la voce la dice."""
    successors, ends = _successors(data), _events_of(data, "end")
    seen: set[str] = set()
    while node not in seen:
        seen.add(node)
        after = successors.get(node, set())
        if not after:
            return (node, None)
        if len(after) != 1:
            return None
        following = next(iter(after))
        if following in ends:
            return (node, following) if closing_steps(data, following) == [node] else None
        node = following
    return None


def _without_unreached(data: PlanData, events: set[str], replacement: str) -> PlanData:
    """Toglie gli eventi che nessuna freccia raggiunge piu', e porta altrove chi li cita."""
    from backend.agents.plan_consolidation import rewrite_references

    still_reached = {edge["target_id"] for edge in _sequence_edges(data)}
    gone = events - still_reached
    if not gone:
        return data
    data["events"] = [event for event in data["events"] if event["id"] not in gone]
    data["flow_edges"] = [edge for edge in data["flow_edges"] if edge["source_id"] not in gone]
    return rewrite_references(data, {end: replacement for end in gone}, {})


# --- le fini sono fini -----------------------------------------------------------


def ends_have_no_way_out(data: PlanData) -> PlanData:
    """Toglie le frecce che partono da una fine, e tiene cio' che dicevano come regola.

    "Se viene rifiutata ne presento una nuova" descrive un altro caso, che parte
    dal suo inizio. Come freccia farebbe ripartire un processo gia' finito.
    """
    ends = _events_of(data, "end")
    leaving = [edge for edge in data.get("flow_edges") or [] if edge["source_id"] in ends]
    if not leaving:
        return data
    labels = _node_labels(data)
    out = {**data, "flow_edges": [edge for edge in data["flow_edges"] if edge["source_id"] not in ends]}
    rules = list(data.get("business_rules") or [])
    for edge in leaving:
        note = str(edge.get("label") or "").strip()
        if note:
            rules.append(f"Dopo «{labels.get(edge['source_id'], edge['source_id'])}» parte un nuovo caso: {note}.")
    out["business_rules"] = list(dict.fromkeys(rules))
    return out


# --- un'azienda, un pool -----------------------------------------------------------


def one_company(data: PlanData, *, unified_actors: Iterable[str] = ()) -> PlanData:
    """I pool che ogni voce ha dato alla propria azienda diventano uno, con una corsia per ruolo.

    La regola e' quella con cui il compilatore piega gia' i pool interni nel
    disegno (`resolve_pool_topology`): qui il piano dice la stessa cosa del
    disegno, invece di arrivare al consulente con quattro organizzazioni.

    Args:
        data: Il piano fuso.
        unified_actors: Id e nomi degli attori assorbiti in un altro. "Buyer",
            riconosciuta come l'ufficio Acquisti, non resta fra chi partecipa
            come un estraneo fuori dal perimetro.
    """
    from backend.bpmn.topology import resolve_pool_topology

    if not data.get("bpmn_topology"):
        return data
    working = list(
        dict.fromkeys(
            actor
            for key in ("steps", "decisions", "events")
            for entry in data.get(key) or []
            for actor in entry.get("actor_ids") or []
        )
    )
    resolved = resolve_pool_topology(
        topology=BpmnParticipantTopology.model_validate(data["bpmn_topology"]),
        participants=[ProcessParticipant.model_validate(item) for item in data.get("participants") or []],
        actors=[ProcessActor.model_validate(item) for item in data.get("actors") or []],
        working_actor_ids=frozenset(working),
    )
    primary = resolved.primary_pool
    declared = {pool["id"]: pool for pool in data["bpmn_topology"].get("pools") or []}
    if primary is None or any(pool.key not in declared for pool in resolved.pools):
        # Senza pool dichiarati li deduce il compilatore: qui non c'e' niente da piegare.
        return data

    labels = {actor["id"]: actor.get("label") or actor["id"] for actor in data.get("actors") or []}
    outside = {actor for pool in resolved.pools if pool.key != primary.key for actor in pool.actor_ids}
    lanes: list[dict[str, Any]] = []
    placed: set[str] = set()
    for lane in resolved.lanes:
        own = [actor for actor in lane.actor_ids if actor in working and actor not in placed | outside]
        if lane.pool_key != primary.key or not own:
            continue
        placed.update(own)
        lanes.append({"id": lane.key, "label": labels[own[0]] if len(own) == 1 else lane.label, "pool_id": primary.key, "actor_ids": own})
    lanes.extend(
        {"id": f"lane_{actor}", "label": labels[actor], "pool_id": primary.key, "actor_ids": [actor]}
        for actor in working
        if actor in labels and actor not in placed | outside
    )
    placed = {actor for lane in lanes for actor in lane["actor_ids"]}

    folded = set(declared) - {pool.key for pool in resolved.pools}
    company = primary.participant_id
    gone = {declared[key].get("participant_id") for key in folded} - {None, company}
    same = {_folded(name) for name in unified_actors}
    gone |= {
        item["id"]
        for item in data.get("participants") or []
        if item["id"] != company and same & {_folded(item["id"]), _folded(item.get("label"))}
    }
    alias = dict.fromkeys(gone, company)

    participants = []
    for item in data.get("participants") or []:
        if item["id"] in gone:
            continue
        actor = item.get("actor_id") or next(
            (key for key in placed if labels[key].casefold() == str(item.get("label") or "").casefold()), None
        )
        if actor in placed and item["id"] != company:
            # Chi svolge un passaggio e' nel processo, anche se una fonte che non
            # ne vede il lavoro lo ha messo fuori dal suo perimetro.
            item = {**item, "actor_id": actor, "bpmn_container": "lane", "parent_pool_id": primary.key}
        participants.append(item)
    inside = {item["id"] for item in participants if item.get("bpmn_container") == "lane"} | gone

    topology = {
        **data["bpmn_topology"],
        "pools": [
            {**declared[pool.key], "actor_ids": [a for a in pool.actor_ids if pool.key != primary.key or a not in outside]}
            for pool in resolved.pools
        ],
        "lanes": lanes,
        "message_flows": [
            {
                **flow,
                "from_participant_id": alias.get(flow.get("from_participant_id"), flow.get("from_participant_id")),
                "to_participant_id": alias.get(flow.get("to_participant_id"), flow.get("to_participant_id")),
            }
            for flow in data["bpmn_topology"].get("message_flows") or []
        ],
        **{
            key: [item for item in data["bpmn_topology"].get(key) or [] if item not in inside]
            for key in ("black_box_participant_ids", "out_of_scope_participant_ids")
        },
    }
    return {**data, "participants": participants, "bpmn_topology": topology}


# --- i pezzi che nessuna fonte aggancia ------------------------------------------------


@dataclass(frozen=True)
class LoosePiece:
    """Una parte del processo che le fonti raccontano senza dire dove si innesta."""

    nodes: frozenset[str]
    first: str
    last: str


def _loose_pieces(data: Mapping[str, Any], start_id: str) -> list[LoosePiece]:
    """I pezzi che non toccano il flusso che parte da `start_id`, in ordine di piano.

    Un secondo innesco che confluisce nel processo ne fa gia' parte: si guarda il
    collegamento, non la direzione.
    """
    neighbours: dict[str, set[str]] = {}
    for source, targets in _successors(data).items():
        for target in targets:
            neighbours.setdefault(source, set()).add(target)
            neighbours.setdefault(target, set()).add(source)
    for exception in data.get("exceptions") or []:
        host = exception.get("attached_to_step_id")
        if host:
            neighbours.setdefault(host, set()).add(exception["id"])
            neighbours.setdefault(exception["id"], set()).add(host)
    order = list(_node_labels(data))
    starts, ends = _events_of(data, "start"), _events_of(data, "end")
    steps = {step["id"] for step in data.get("steps") or []}
    seen = _reachable(neighbours, start_id)
    pieces: list[LoosePiece] = []
    for node in order:
        if node in seen:
            continue
        nodes = _reachable(neighbours, node)
        seen |= nodes
        told = [item for item in order if item in nodes]
        if steps & nodes:
            first = next((item for item in told if item in starts), told[0])
            last = next(
                (item for item in told if item in ends and closing_step(data, item)),
                next((item for item in told if item in ends), told[-1]),
            )
            pieces.append(LoosePiece(nodes=frozenset(nodes), first=first, last=last))
    return pieces


def _without_unplaced_events(data: PlanData) -> PlanData:
    """Un'attesa che nessuna freccia tocca non ha un posto nel disegno: diventa un'osservazione.

    "Aspetto l'esito" detto accanto a "ricevo l'esito": da sola basterebbe a far
    trattare l'intero piano come un racconto senza frecce.
    """
    touched = {node for edge in data["flow_edges"] for node in (edge["source_id"], edge["target_id"])}
    touched |= {target for targets in _successors(data).values() for target in targets}
    unplaced = [
        event for event in data.get("events") or [] if event["id"] not in touched and event["type"] not in {"start", "end"}
    ]
    if not unplaced:
        return data
    gone = {event["id"] for event in unplaced}
    notes = [
        {
            "id": f"unplaced_{event['id']}",
            "finding": f"«{event['label']}» è raccontato, ma le fonti non dicono in quale punto del percorso avviene.",
            "category": "activity",
            "severity": "note",
            "recommendation": None,
        }
        for event in unplaced
    ]
    return {
        **data,
        "events": [event for event in data["events"] if event["id"] not in gone],
        "consultant_findings": [*(data.get("consultant_findings") or []), *notes],
        **{
            key: [node for node in data.get(key) or [] if node not in gone] for key in ("main_success_path", "sequence")
        },
    }


def close_loose_pieces(
    data: PlanData,
    *,
    start_id: str | None,
    source_paths: Mapping[str, list[str]],
    partial_boundaries: Mapping[str, Mapping[str, Any]],
) -> PlanData:
    """Da' a ogni pezzo staccato il suo inizio e la sua fine, e chiede dove si innesta.

    Senza inizio e fine il compilatore ricuce i pezzi nell'ordine in cui li legge,
    e il disegno afferma passaggi che nessuno ha raccontato. L'inizio e la fine
    sono quelli che la voce dichiara; dove tace, il disegno lo dice.
    """
    from backend.bpmn.graph_mode import plan_is_a_graph

    if not start_id or not data.get("flow_edges"):
        return data
    out = _without_unplaced_events(json.loads(json.dumps(data)))
    edges = _sequence_edges(out)
    sources = {edge["source_id"] for edge in edges}
    targets = {edge["target_id"] for edge in edges}

    steps = {step["id"] for step in out.get("steps") or []}

    def declared(step_id: str, key: str) -> str | None:
        """Il confine della voce che comincia, o finisce, proprio con questo passaggio."""
        position = 0 if key == "start_event" else -1
        for name, path in source_paths.items():
            own = [node for node in path if node in steps]
            if own and own[position] == step_id:
                return (partial_boundaries.get(name) or {}).get(key)
        return None

    if not _loose_pieces(out, start_id) and (
        not _events_of(out, "end") or plan_is_a_graph(ProcessUnderstanding.model_validate(out))
    ):
        return out
    told = [
        [node for node in path if node in steps]
        for path in [*source_paths.values(), *((item.get("sequence") or []) for item in out.get("alternative_paths") or [])]
    ]
    if any(before not in sources or after not in targets for path in told for before, after in pairwise(path)):
        # Una voce ha raccontato questi passaggi in fila, senza le frecce: l'ordine
        # c'e', e spezzarlo in pezzi butterebbe via il suo racconto. Lo ricuce il
        # compilatore dei percorsi.
        return data
    for step in out.get("steps") or []:
        for missing, kind, key, unstated in (
            (step["id"] not in targets, "start", "start_event", UNSTATED_START),
            (step["id"] not in sources, "end", "success_end", UNSTATED_END),
        ):
            if not missing:
                continue
            event_id = f"{kind}_{step['id']}"
            out["events"].append({"id": event_id, "label": declared(step["id"], key) or unstated, "type": kind})
            source, target = (event_id, step["id"]) if kind == "start" else (step["id"], event_id)
            out["flow_edges"].append(
                {"id": f"edge_{event_id}", "source_id": source, "target_id": target, "label": "", "kind": "sequence"}
            )
    if not plan_is_a_graph(ProcessUnderstanding.model_validate(out)):
        return data

    known = {item.get("question") for item in out.get("unknowns") or []}
    out.setdefault("unknowns", []).extend(
        question
        for question in (_question(out, piece, start_id, source_paths) for piece in _loose_pieces(out, start_id))
        if question["question"] not in known
    )
    return out


def _spoken_name(data: Mapping[str, Any], node: str) -> str:
    """Il nome di un capo del pezzo: quello del passaggio, quando l'evento lo ha messo il runtime."""
    labels = _node_labels(data)
    if labels[node] == UNSTATED_START:
        return labels[next(edge["target_id"] for edge in _sequence_edges(data) if edge["source_id"] == node)]
    if labels[node] == UNSTATED_END:
        return labels[next(edge["source_id"] for edge in _sequence_edges(data) if edge["target_id"] == node)]
    return labels[node]


def _question_text(data: Mapping[str, Any], piece: LoosePiece) -> str:
    # I nomi vanno per primi: l'id della domanda ne tiene solo l'inizio, e due
    # pezzi diversi non devono avere la stessa risposta.
    first, last = _spoken_name(data, piece.first), _spoken_name(data, piece.last)
    told = f"«{first}»" if first == last else f"Da «{first}» a «{last}»"
    return f"{told}: come si collega questa parte al resto del processo?"


def _joints(data: Mapping[str, Any], start_id: str) -> tuple[list[str], str | None]:
    """Dove un pezzo si puo' innestare: dopo le fini del flusso noto, o dove il flusso aspetta qualcosa.

    "Richiesta ricevuta" e' il punto in cui il lavoro arriva da fuori: prima di
    offrire il primo passaggio si offre quello.
    """
    successors = _successors(data)
    known = _reachable(successors, start_id)
    # Dopo "richiesta respinta" il lavoro non prosegue: non e' un posto da offrire.
    failed = [str(name) for name in (data.get("boundaries") or {}).get("failure_ends") or []]

    def fails(event: Mapping[str, Any]) -> bool:
        label = str(event.get("label") or "")
        return any(
            _folded(name) in {_folded(event["id"]), _folded(label)} or len(content_stems(name) & content_stems(label)) > 1
            for name in failed
        )

    # Dove una voce si fermava e un'altra ha ripreso il lavoro puo' riprendere anche una terza.
    resumed = [edge["source_id"] for edge in _sequence_edges(data) if str(edge.get("id")).startswith(RESUMES)]
    ends = [node for node in dict.fromkeys(resumed) if node in known] + [
        event["id"]
        for event in data.get("events") or []
        if event.get("type") == "end"
        and event["id"] in known
        and closing_step(data, event["id"])
        and not fails(event)
    ]
    starts, order = _events_of(data, "start") - {start_id}, _node_labels(data)
    waiting = next((node for node in order if node in starts and _reachable(successors, node) & known), None)
    if waiting:
        return ends, waiting
    steps = {step["id"] for step in data.get("steps") or []}
    first = next(iter(sorted(successors.get(start_id, ()))), None)
    return ends, first if first in steps else None


def _question(
    data: Mapping[str, Any], piece: LoosePiece, start_id: str, source_paths: Mapping[str, list[str]]
) -> dict[str, Any]:
    labels = _node_labels(data)
    voices = [name for name, path in source_paths.items() if piece.nodes & set(path)]
    ends, first = _joints(data, start_id)
    options = [
        {
            "label": f"Viene dopo «{labels[end]}»",
            "implication": f"Dopo «{labels[end]}» il processo prosegue con «{_spoken_name(data, piece.first)}».",
        }
        for end in ends[:3]
    ]
    if first and closing_step(data, piece.last):
        options.append(
            {
                "label": f"Porta a «{labels[first]}»",
                "implication": f"Il processo può partire anche da «{_spoken_name(data, piece.first)}».",
            }
        )
    options.append(
        {"label": STAYS_APART, "implication": "Nel diagramma resta un flusso a sé, con il suo inizio e la sua fine."}
    )
    told_by = " e ".join(voices) or "Una fonte"
    return {
        "question": _question_text(data, piece),
        "affects": "Ordine dei passaggi",
        "severity": "non_blocking",
        "grounded_in": f"{told_by}: questa parte è raccontata, ma nessuna fonte dice da dove arriva o dove porta.",
        "options": options,
    }


def _known_start(data: Mapping[str, Any]) -> str | None:
    """L'inizio del flusso noto: il primo elemento del percorso, o l'evento che lo innesca."""
    path = data.get("main_success_path") or data.get("sequence") or []
    if not path:
        return None
    starts = _events_of(data, "start")
    if path[0] in starts:
        return path[0]
    return next(
        (edge["source_id"] for edge in _sequence_edges(data) if edge["target_id"] == path[0] and edge["source_id"] in starts),
        path[0],
    )


def link_question_ids(plan: ProcessUnderstanding) -> set[str]:
    """Gli id delle domande che chiedono dove si innesta un pezzo del piano.

    Nascono dal grafo, non dal modello: chi filtra le domande generiche le lascia
    passare, perche' la lacuna e' dimostrata.
    """
    data = plan.model_dump(mode="json")
    start_id = _known_start(data)
    if start_id is None:
        return set()
    return {unknown_question_id(_question_text(data, piece)) for piece in _loose_pieces(data, start_id)}


def link_answered_piece(plan: ProcessUnderstanding, question: str, answer: str) -> ProcessUnderstanding | None:
    """Il piano con il pezzo agganciato dove dice la risposta.

    Args:
        plan: Il piano che ha posto la domanda.
        question: La domanda a cui il consulente ha risposto.
        answer: La risposta, com'e' scritta nell'alternativa scelta.

    Returns:
        Il piano nuovo, o ``None`` quando la domanda non riguarda un aggancio o la
        risposta non e' una delle alternative: un testo libero resta registrato e
        non si interpreta qui.
    """
    from backend.agents.plan_consolidation import derive_path_order, rewrite_references

    data = plan.model_dump(mode="json")
    labels = _node_labels(data)
    start_id = _known_start(data)
    if start_id is None:
        return None
    piece = next(
        (
            item
            for item in _loose_pieces(data, start_id)
            if unknown_question_id(_question_text(data, item)) == unknown_question_id(question)
        ),
        None,
    )
    if piece is None:
        return None

    ends, first = _joints(data, start_id)
    after = next((end for end in ends if answer.strip() == f"Viene dopo «{labels[end]}»"), None)
    alias: dict[str, str] = {}
    if after is not None:
        # _joints offre passaggi, o fini con un passaggio che le chiude.
        source = closing_step(data, after) or after
        if source != after:
            alias[after] = source
        target = piece.first
        if labels[target] == UNSTATED_START:
            # Adesso l'inizio si sa: il segnaposto lascia il posto al passaggio.
            target = next(edge["target_id"] for edge in _sequence_edges(data) if edge["source_id"] == piece.first)
            data["events"] = [event for event in data["events"] if event["id"] != piece.first]
            data["flow_edges"] = [edge for edge in data["flow_edges"] if edge["source_id"] != piece.first]
        data = continue_after(data, end_id=after, source=source, target=target)
    elif first and answer.strip() == f"Porta a «{labels[first]}»":
        closing = closing_step(data, piece.last)
        if closing is None:
            return None
        alias[piece.last] = closing
        data = continue_after(data, end_id=piece.last, source=closing, target=first)
    else:
        return None
    data = rewrite_references(data, alias, {})
    if data.get("boundaries") and after is not None:
        data["boundaries"]["success_end"] = labels[piece.last]
    ordered, *_ = derive_path_order(data, start_id=start_id, start_basis="agent")
    ordered["quality_report"] = None
    return ProcessUnderstanding.model_validate(_with_current_options(ordered, start_id))


def _with_current_options(data: PlanData, start_id: str) -> PlanData:
    """Le domande ancora aperte offrono i punti di innesto che ci sono adesso.

    Un aggancio toglie una fine e ne porta un'altra: un'alternativa che nomina
    quella di prima si potrebbe scegliere, e non cambierebbe niente.
    """
    current = {
        unknown_question_id(question["question"]): question["options"]
        for question in (_question(data, piece, start_id, {}) for piece in _loose_pieces(data, start_id))
    }
    return {
        **data,
        "unknowns": [
            {**item, "options": current[unknown_question_id(item["question"])]}
            if not item.get("answer") and unknown_question_id(item["question"]) in current
            else item
            for item in data.get("unknowns") or []
        ],
    }


def continue_after(data: PlanData, *, end_id: str, source: str, target: str) -> PlanData:
    """La fine di una voce e' il punto in cui un'altra riprende: il flusso prosegue.

    La fine sparisce nel passaggio che la chiudeva. L'inizio dell'altra voce
    diventa un evento in mezzo al flusso: "Fattura ricevuta" e' un'attesa vera.
    Chi chiama riscrive i riferimenti a `end_id` su `source`.
    """
    starts = _events_of(data, "start")
    return {
        **data,
        "events": [
            {**event, "type": "intermediate"} if event["id"] == target and target in starts else event
            for event in data["events"]
            if event["id"] != end_id
        ],
        "flow_edges": [
            *(data.get("flow_edges") or []),
            {"id": f"handoff_{source}_{target}", "source_id": source, "target_id": target, "label": "", "kind": "sequence"},
        ],
    }


def other_triggers_are_paths(data: PlanData, start_id: str | None) -> PlanData:
    """Un secondo innesco che confluisce nel processo e' un percorso alternativo, non la coda.

    "La delegata raccoglie le richieste del reparto" porta alla stessa verifica
    della richiesta del tecnico: elencarla dopo la fattura racconterebbe un
    ordine falso.
    """
    from backend.bpmn.graph_mode import plan_is_a_graph

    if not start_id or not plan_is_a_graph(ProcessUnderstanding.model_validate(data)):
        return data
    successors, labels = _successors(data), _node_labels(data)
    main = _reachable(successors, start_id)
    steps = {step["id"] for step in data["steps"]}
    paths = list(data.get("alternative_paths") or [])
    moved: set[str] = set()
    for trigger in [event["id"] for event in data["events"] if event["type"] == "start" and event["id"] not in main]:
        reached = _reachable(successors, trigger)
        own = reached - main
        rejoins = next((t for node in labels if node in own for t in sorted(successors.get(node, ())) if t in main), None)
        if rejoins is None:
            continue
        moved |= own
        order = [node for node in data.get("main_success_path") or [] if node in own & steps]
        paths.append(
            {
                "id": f"path_{trigger}",
                "label": f"Avvio da «{labels[trigger]}»",
                "trigger_or_condition": labels[trigger],
                "sequence": order or [node for node in labels if node in own & steps],
                "rejoins_at": rejoins,
            }
        )
    if not moved:
        return data
    return {
        **data,
        "alternative_paths": paths,
        **{key: [node for node in data.get(key) or [] if node not in moved] for key in ("main_success_path", "sequence")},
    }


# --- di cosa parla il piano ---------------------------------------------------------------


def describe_whole_process(
    data: PlanData, *, process_name: str, voices: Iterable[str], start_id: str | None
) -> PlanData:
    """Titolo e perimetro del processo intero, non quelli dell'ultima fonte letta."""
    names = list(voices)
    if len(names) < 2:
        return data
    labels = _node_labels(data)
    boundaries = data.get("boundaries") or {}
    first = labels.get(start_id or "") or boundaries.get("start_event")
    last = boundaries.get("success_end")
    span = f"Da «{first}» a «{labels.get(last, last)}». " if first and last else ""
    return {**data, "title": process_name, "scope": f"{span}Ricostruito da {len(names)} fonti: {', '.join(names)}."}
