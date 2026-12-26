"""Dove si perde il processo fra il testo e il disegno: nella lettura, nell'unione dei passi o nell'ordine.

Tre conti sui piani congelati, per split e mai per singolo caso (B si misura, non si legge):

- `lost_activities`: che fine ha fatto un'attivita' del riferimento che il piano non ha;
- `order_kept`: fra le attivita' riconosciute, l'ordine vero si ritrova, e quello che non c'e' resta aperto?
  Si conta per le prove di KD-M4 e per il solo ordine del racconto, che e' il termine di paragone;
- `evidence_kept`: la struttura trovata da un miner rispetta cio' che le fonti hanno detto? Non serve il riferimento.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Set as AbstractSet
from itertools import combinations

from backend.agents.plan_coherence import reachable
from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.behaviour.evidence import Behaviour
from backend.eventlog.discovery import Block
from backend.process_understanding import ProcessUnderstanding
from tests.evals.bef4llm import Model
from tests.evals.graph_metrics import EVIDENCE_MATCH_THRESHOLD, label_score
from tests.evals.kdb.structure import match_names


def recognised(plan: ProcessUnderstanding, reference: Model, glossary: Mapping[str, str]) -> dict[str, str]:
    """`passo del piano -> attivita' del riferimento`."""
    steps = {step.id: glossary.get(step.label, step.label) for step in plan.steps}
    return match_names(steps, {node.id: node.name for node in reference.activities})


def lost_activities(plan: ProcessUnderstanding, reference: Model, found: Mapping[str, str], texts: list[str]) -> Counter[str]:
    """Le attivita' del riferimento senza un passo: dove stanno le loro parole?

    `unpaired` viene prima di `merged`: se le cita anche un passo che il
    confronto non ha abbinato, l'attivita' puo' avere un passo suo con altre
    parole, e non si conta come unita.
    """
    places = {
        "unpaired": [quote for step in plan.steps if step.id not in found for quote in step.source_evidence],
        "merged": [quote for step in plan.steps if step.id in found for quote in step.source_evidence],
        "elsewhere": [quote for group in (plan.decisions, plan.events) for one in group for quote in one.source_evidence],
        "unread": [sentence for text in texts for sentence in re.split(r"(?<=[.!?;])\s+", text)],
    }
    count: Counter[str] = Counter(reference=len(reference.activities), recognised=len(found))
    for node in reference.activities:
        if node.id not in found.values():
            count[
                next(
                    (name for name, said in places.items() if any(label_score(one, [node.name]) >= EVIDENCE_MATCH_THRESHOLD for one in said)),
                    "other_words",
                )
            ] += 1
    return count


def told_after(plan: ProcessUnderstanding) -> dict[str, set[str]]:
    """L'ordine del racconto: ogni passo prima di quelli elencati dopo."""
    steps = [step.id for step in plan.steps]
    return {step: set(steps[place + 1 :]) for place, step in enumerate(steps)}


def proven_after(plan: ProcessUnderstanding, sources: list[dict]) -> dict[str, set[str]]:
    """Cio' che le prove di KD-M4 mettono dopo ogni passo, anche attraverso eventi e decisioni.

    Dentro un giro si passa nei due versi: li' decide il cammino senza i ritorni.
    """
    onward: defaultdict[str, set[str]] = defaultdict(set)
    ahead: defaultdict[str, set[str]] = defaultdict(set)
    for relation in described(plan, sources, verify_plan_provenance(plan, sources)).relations:
        if relation.kind in ("precedes", "next") and relation.standing != "contradicted":
            onward[relation.source].add(relation.target)
            if not relation.returns:
                ahead[relation.source].add(relation.target)
    steps = [step.id for step in plan.steps]
    reached = {step: reachable(onward, step) - {step} for step in steps}
    first = {step: reachable(ahead, step) - {step} for step in steps}
    return {
        step: {other for other in steps if other in reached[step] and (step not in reached[other] or other in first[step])} for step in steps
    }


def order_kept(said: Mapping[str, AbstractSet[str]], reference: Model, found: Mapping[str, str]) -> Counter[str]:
    """Le coppie di attivita' riconosciute. Dove il riferimento non ha un ordine, darne uno e' `invented`; i giri non si contano."""
    real = {step: reference.reachable(node) for step, node in found.items()}
    count: Counter[str] = Counter()
    for one, other in combinations(found, 2):
        forward, back = found[other] in real[one], found[one] in real[other]
        if forward and back:
            continue
        if back:
            one, other = other, one
        there, here = other in said[one], one in said[other]
        if forward or back:
            count["loop" if there and here else "right" if there else "reversed" if here else "silent"] += 1
        else:
            count["invented" if there != here else "left_open"] += 1
    return count


#: Dove devono stare, l'una rispetto all'altra, due attivita' legate da una relazione. Un pezzo indivisibile non si giudica.
_PLACES = {"precedes": "before", "next": "before", "response": "before", "exclusive": "choice", "parallel": "parallel"}


def evidence_kept(block: Block, behaviour: Behaviour) -> Counter[str]:
    """Le relazioni fra attivita' che la struttura rispetta (`kept`), nega (`broken`), non sa dire (`unread`) o perde (`lost`)."""
    drawn = block.steps()
    steps = {one.ref for one in behaviour.activities if one.part_of is None}
    counted: Counter[str] = Counter()
    for one in behaviour.relations:
        if {one.source, one.target} <= steps and one.source != one.target and one.standing != "contradicted":
            if not {one.source, one.target} <= drawn:
                counted["lost"] += 1
                continue
            place, repeats = _place(block, one.source, one.target)
            kept = repeats if one.returns else place == _PLACES.get(one.kind)
            judged = place != "flow" and (one.returns or one.kind in _PLACES)
            counted["unread" if not judged else "kept" if kept else "broken"] += 1
    return counted


def _place(block: Block, one: str, other: str, *, repeats: bool = False) -> tuple[str, bool]:
    """Come stanno due attivita' nel blocco piu' piccolo che le tiene insieme, e se un giro le contiene tutte e due."""
    repeats = repeats or block.kind == "loop"
    where = {ref: at for at, child in enumerate(block.children) for ref in (one, other) if ref in child.steps()}
    if where[one] == where[other]:
        return _place(block.children[where[one]], one, other, repeats=repeats)
    if block.kind == "sequence":
        return "before" if where[one] < where[other] else "after", repeats
    # In un giro il rifacimento viene dopo il corpo, e il corpo dopo il rifacimento.
    return "before" if block.kind == "loop" else block.kind, repeats
