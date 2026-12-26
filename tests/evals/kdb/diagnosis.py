"""Dove si perde il processo fra il testo e il disegno: nella lettura, nell'unione dei passi o nell'ordine.

Due conti sui piani congelati, per split e mai per singolo caso (B si misura, non si legge):

- `lost_activities`: che fine ha fatto un'attivita' del riferimento che il piano non ha;
- `order_kept`: fra le attivita' riconosciute, quante volte le prove di KD-M4 dicono l'ordine vero.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping

from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.process_understanding import ProcessUnderstanding
from tests.evals.bef4llm import Model
from tests.evals.graph_metrics import EVIDENCE_MATCH_THRESHOLD, label_score
from tests.evals.kdb.structure import match_names


def recognised(plan: ProcessUnderstanding, reference: Model, glossary: Mapping[str, str]) -> dict[str, str]:
    """`passo del piano -> attivita' del riferimento`."""
    steps = {step.id: glossary.get(step.label, step.label) for step in plan.steps}
    return match_names(steps, {node.id: node.name for node in reference.activities})


def lost_activities(plan: ProcessUnderstanding, reference: Model, found: Mapping[str, str], texts: list[str]) -> Counter[str]:
    """Le attivita' del riferimento senza un passo: le sue parole stanno nella citazione di un passo, altrove nel piano, o solo nel testo?"""
    places = {
        "merged": [quote for step in plan.steps for quote in step.source_evidence],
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


def order_kept(plan: ProcessUnderstanding, reference: Model, found: Mapping[str, str], sources: list[dict]) -> Counter[str]:
    """Le coppie ordinate nel riferimento: dette dalle prove, dette al contrario, dentro un giro o taciute."""
    following: defaultdict[str, set[str]] = defaultdict(set)
    for relation in described(plan, sources, verify_plan_provenance(plan, sources)).relations:
        if relation.kind in ("precedes", "next") and relation.standing != "contradicted":
            following[relation.source].add(relation.target)

    def after(start: str) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            stack.extend(new := following[stack.pop()] - seen)
            seen |= new
        return seen

    said = {step: after(step) for step in found}
    real = {step: reference.reachable(node) for step, node in found.items()}
    count: Counter[str] = Counter()
    for one, node in found.items():
        for other, target in found.items():
            if target in real[one] and node not in real[other]:
                verdict = {(True, False): "right", (False, True): "reversed", (True, True): "loop"}
                count[verdict.get((other in said[one], one in said[other]), "silent")] += 1
    return count
