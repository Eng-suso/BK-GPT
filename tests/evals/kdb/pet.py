"""PET come riferimento: dalle annotazioni sul testo a un modello che si confronta.

PET (Bellan et al. 2022) annota parole, non disegni. Le relazioni `flow` fra
attivita', gateway e condizioni sono pero' un grafo, e qui diventano lo stesso
`Model` degli altri riferimenti: le metriche restano una sola versione.

Cosa PET non dice, e quindi non si misura su PET: i join, gli inizi e le fini
dichiarate, i cicli, le corsie oltre a chi esegue.

Il punteggio con il protocollo pubblicato (parole esatte, menzione per
menzione) sta in `published.py`: e' un'altra misura e non si mescola a questa.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from tests.evals.bef4llm import Model, Node, optimal_assignment, semantic_label_similarity
from tests.evals.kdb.scores import Counts
from tests.evals.kdb.structure import MATCH_THRESHOLD

_TAGS = {
    "Activity": "task",
    "XOR Gateway": "exclusiveGateway",
    "AND Gateway": "parallelGateway",
    # Una condizione e' un punto del flusso che si attraversa: ne' lavoro ne' scelta.
    "Condition Specification": "intermediateCatchEvent",
}
_PRONOUNS = frozenset("i me my you he him his she her it its we us our they them their this that these those who which".split())

Aliases = dict[str, list[str]]


@dataclass(frozen=True)
class PetReference:
    model: Model
    actors: Aliases
    objects: Aliases
    rules: Aliases
    uses: frozenset[tuple[str, str]]  # (attivita', oggetto)


def read_pet(document: dict) -> PetReference:
    tokens = [token["text"] for token in document["tokens"]]
    mentions = document["mentions"]

    def text(index: int) -> str:
        return " ".join(tokens[i] for i in sorted(mentions[index]["tokenDocumentIndices"]))

    owner = {index: f"e{number}" for number, entity in enumerate(document["entities"]) for index in entity["mentionIndices"]}

    def named(kind: str) -> Aliases:
        found: Aliases = defaultdict(list)
        for index, mention in enumerate(mentions):
            if mention["type"] == kind and text(index).casefold() not in _PRONOUNS:
                found[owner[index]].append(text(index))
        return dict(found)

    actors, objects = named("Actor"), named("Activity Data")
    used: dict[int, list[int]] = defaultdict(list)
    performer: dict[int, str] = {}
    twin = {index: index for index in range(len(mentions))}
    for relation in document["relations"]:
        head, tail = relation["headMentionIndex"], relation["tailMentionIndex"]
        if relation["type"] == "uses":
            used[head].append(tail)
        elif relation["type"] == "actor performer":
            # «io», «lui»: il testo non dice chi, quindi non c'e' un esecutore da pretendere.
            if owner[tail] in actors:
                performer[head] = actors[owner[tail]][0]
        elif relation["type"] == "same gateway":
            first, second = sorted((_root(twin, head), _root(twin, tail)))
            twin[second] = first
    model = Model(processes=["pet"])
    for index, mention in enumerate(mentions):
        if mention["type"] in _TAGS and _root(twin, index) == index:
            words = [text(index), *(text(data) for data in used[index])] if mention["type"] == "Activity" else [text(index)]
            model.nodes[f"m{index}"] = Node(
                id=f"m{index}", tag=_TAGS[mention["type"]], name=" ".join(words), process="pet", lane=performer.get(index, "")
            )
    for relation in document["relations"]:
        if relation["type"] == "flow":
            source, target = (f"m{_root(twin, relation[key])}" for key in ("headMentionIndex", "tailMentionIndex"))
            if source in model.nodes and target in model.nodes and source != target:
                model.sequence_flows.append((source, target))
    return PetReference(
        model=model,
        actors=actors,
        objects=objects,
        rules={f"m{i}": [text(i)] for i, mention in enumerate(mentions) if mention["type"] == "Condition Specification"},
        uses=frozenset((f"m{a}", owner[d]) for a, data in used.items() for d in data if owner[d] in objects),
    )


def _root(parent: dict[int, int], key: int) -> int:
    while parent[key] != key:
        key = parent[key]
    return key


def match_aliases(mine: Mapping[str, str], theirs: Aliases) -> dict[str, str]:
    """Come `match_names`, ma il riferimento ha piu' modi di chiamare la stessa cosa."""
    left, right = sorted(mine), sorted(theirs)
    scores = []
    for item in left:
        best = [max(semantic_label_similarity(mine[item], alias) for alias in theirs[other]) for other in right]
        scores.append([score if score >= MATCH_THRESHOLD else 0.0 for score in best])
    return {left[i]: right[j] for i, j in optimal_assignment(scores)}


def compare_knowledge(plan: dict, reference: PetReference, activities: Mapping[str, str], glossary: Mapping[str, str]) -> dict[str, Counts]:
    """Attori, oggetti, regole e chi usa cosa. `activities`: etichetta del passo -> attivita' di PET."""

    def told(label: str | None) -> str:
        return glossary.get(label or "", label or "")

    actors = {item["id"]: told(item["label"]) for item in plan.get("actors") or []}
    objects = {item["id"]: told(item["label"]) for item in plan.get("data_objects") or []}
    handled: set[tuple[str, str]] = set()
    for step in plan.get("steps") or []:
        for ref in [*(step.get("inputs") or []), *(step.get("outputs") or [])]:
            key = ref if ref in objects else next((k for k, name in objects.items() if name == told(ref)), f"t:{ref}")
            objects.setdefault(key, told(ref))
            handled.add((step["label"], key))
    rules = {
        f"{decision['id']}:{number}": told(outcome.get("condition") or outcome.get("label"))
        for decision in plan.get("decisions") or []
        for number, outcome in enumerate(decision.get("outcome_details") or [])
    }
    found = {name: match_aliases(mine, theirs) for name, mine, theirs in (
        ("actor", actors, reference.actors), ("object_type", objects, reference.objects), ("business_rule", rules, reference.rules)
    )}
    named = found["object_type"]
    relations = {(activities.get(step, f"?{step}"), named.get(item, f"?{item}")) for step, item in handled}
    return {
        "actor": Counts(len(found["actor"]), len(actors), len(reference.actors)),
        "object_type": Counts(len(named), len(objects), len(reference.objects)),
        "business_rule": Counts(len(found["business_rule"]), len(rules), len(reference.rules)),
        "object_relation": Counts(len(relations & reference.uses), len(relations), len(reference.uses)),
    }
