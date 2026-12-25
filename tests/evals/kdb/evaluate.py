"""Un'uscita del motore contro la verita' di un'istanza: un rapporto solo, sempre lo stesso.

Chi prepara l'uscita non passa di qui: `Outcome` contiene solo cio' che il
motore ha prodotto dalle fonti. La verita' si legge qui dentro e basta.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from backend.agents.plan_provenance import verify_plan_provenance
from tests.evals.bef4llm import Model, semantic_metrics
from tests.evals.graph_metrics import (
    EVIDENCE_MATCH_THRESHOLD,
    ReferenceCase,
    compare,
    knowledge_metrics,
    label_score,
    parse_bpmn,
)
from tests.evals.kdb.behaviour import compare_behaviour
from tests.evals.kdb.corpus import ROOT, Instance
from tests.evals.kdb.pet import compare_knowledge, read_pet
from tests.evals.kdb.quality import bpmn_quality
from tests.evals.kdb.reading import read_model
from tests.evals.kdb.scores import Counts, of_sets, summary
from tests.evals.kdb.structure import compare_structure, match_names, rename


@dataclass(frozen=True)
class Outcome:
    """Cio' che un motore ha consegnato. `glossary` traduce le etichette, senza aver visto il riferimento."""

    xml: str | None
    plan: dict | None = None
    glossary: Mapping[str, str] = field(default_factory=dict)
    error: str = ""
    seconds: float | None = None


@dataclass
class Report:
    instance: str
    family: str
    domain: str
    structure: tuple[str, ...] = ()
    error: str = ""
    seconds: float | None = None
    counts: dict[str, Counts] = field(default_factory=dict)
    behaviour: dict[str, dict] = field(default_factory=dict)
    similarity: float | None = None
    quality: dict = field(default_factory=dict)
    knowledge: dict = field(default_factory=dict)
    golden: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        plain = {key: value for key, value in vars(self).items() if value not in ({}, None, "", ())}
        return {**plain, "counts": {name: counts.as_dict() for name, counts in self.counts.items()}}


def plan_knowledge(plan: dict, sources: list[dict]) -> dict:
    """Quanto del piano si puo' ricondurre a una fonte, e quanto ammette di non sapere."""
    elements = verify_plan_provenance(plan, sources).elements
    declared = [e for name in ("actors", "steps", "decisions", "events", "data_objects") for e in plan.get(name) or []]
    total = len(elements)

    def share(*statuses: str) -> float | None:
        return round(sum(e.status in statuses for e in elements) / total, 4) if total else None

    return {
        "evidence_coverage": round(sum(bool(e.get("source_evidence")) for e in declared) / len(declared), 4) if declared else None,
        "provenance_literal": share("verified"),
        "provenance_supported": share("verified", "paraphrased"),
        "unsupported": share("unverified"),
        "unknowns": len(plan.get("unknowns") or []),
        "assumptions": len(plan.get("assumptions") or []),
    }


def told_order(plan: dict, model: Model) -> dict:
    """I passi raccontati si ritrovano nel disegno, e nell'ordine in cui sono stati raccontati?"""
    drawn: dict[str, str] = {}
    for node in model.activities:
        drawn.setdefault(" ".join(node.name.casefold().split()), node.id)
    steps = {step["id"]: drawn.get(" ".join(step["label"].casefold().split())) for step in plan.get("steps") or []}
    edges = [
        (edge["source_id"], edge["target_id"])
        for edge in plan.get("flow_edges") or []
        if edge.get("kind", "sequence") == "sequence" and edge["source_id"] in steps and edge["target_id"] in steps
    ]
    successors = model.successors()

    def reaches(source: str | None, target: str | None) -> bool:
        if source is None or target is None:
            return False
        seen, stack = set(), list(successors[source])
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node not in seen:
                seen.add(node)
                stack.extend(successors[node])
        return False

    kept = sum(reaches(steps[source], steps[target]) for source, target in edges)
    return {
        "steps": len(steps),
        "steps_lost": sum(node is None for node in steps.values()),
        "told_edges": len(edges),
        "told_edges_kept": kept,
    }


def _hallucinated(plan: dict, sources: list[dict], reference: Model, glossary: Mapping[str, str]) -> int:
    """Passi che nessuna fonte regge e che nemmeno il riferimento conosce."""
    steps = {step["id"]: glossary.get(step["label"], step["label"]) for step in plan.get("steps") or []}
    known = match_names(steps, {node.id: node.name for node in reference.activities})
    elements = verify_plan_provenance(plan, sources).elements
    baseless = {e.element_id for e in elements if e.kind == "step" and e.status == "unverified"}
    return len(baseless - set(known))


def ambiguity(plan: dict, sentences: list[dict], glossary: Mapping[str, str]) -> Counts:
    """Le frasi che i lettori umani trovano ambigue sono quelle su cui il piano fa domande?

    Una domanda riguarda una frase se la cita (`grounded_in`) o se ne riprende
    almeno meta' delle parole. Conta la frase, non quante domande la toccano.
    """
    asked = [
        " ".join(glossary.get(text, text) for text in (item.get("grounded_in") or "", item.get("question") or ""))
        for item in plan.get("unknowns") or []
    ]
    flagged = {
        number
        for number, item in enumerate(sentences)
        if any(label_score(question, [item["sentence"]]) >= EVIDENCE_MATCH_THRESHOLD for question in asked)
    }
    return of_sets(flagged, {number for number, item in enumerate(sentences) if item["ambiguous"]})


def _golden(outcome: Outcome, instance: Instance) -> dict:
    case = ReferenceCase.load(ROOT / "tests" / "golden" / instance.id.split(":")[1])
    found = compare(parse_bpmn(outcome.xml or ""), case).as_dict()
    return {**found, **(knowledge_metrics(outcome.plan, case) if outcome.plan else {})}


def score(instance: Instance, outcome: Outcome) -> Report:
    """Il rapporto di un'istanza. Un motore che non consegna un BPMN prende zero, non un'assenza."""
    report = Report(instance.id, instance.family, instance.domain, error=outcome.error, seconds=outcome.seconds)
    sources = [{"id": s.name, "name": s.name, "content": s.content} for s in instance.sources]
    if outcome.plan:
        report.knowledge = plan_knowledge(outcome.plan, sources)
    drawn = read_model(outcome.xml) if outcome.xml else Model()
    if outcome.xml:
        report.quality = bpmn_quality(outcome.xml)
        if outcome.plan:
            report.knowledge |= told_order(outcome.plan, drawn)
    if instance.dataset == "golden":
        if outcome.xml:
            report.golden = _golden(outcome, instance)
        return report
    if instance.dataset == "ambiguity":
        sentences = (instance.truth.annotations or {})["sentences"]
        report.counts = {"ambiguity": ambiguity(outcome.plan or {}, sentences, outcome.glossary)}
        return report

    pet = read_pet(instance.truth.annotations) if instance.dataset == "pet" and instance.truth.annotations else None
    reference = pet.model if pet else read_model(instance.truth.bpmn or "")
    candidate = rename(drawn, outcome.glossary)
    dimensions = instance.dimensions - {"gateway"} if pet else instance.dimensions
    report.counts, matches = compare_structure(candidate, reference, dimensions)
    if pet:
        labels = {drawn.nodes[mine].name: theirs for mine, theirs in matches.items()}
        report.counts |= compare_knowledge(outcome.plan or {}, pet, labels, outcome.glossary)
    else:
        report.behaviour = compare_behaviour(candidate, reference, matches, instance.id)
        report.similarity = round(sum(s := list(semantic_metrics(candidate, reference).values())) / len(s), 4)
    if outcome.plan:
        report.knowledge["hallucinated_steps"] = _hallucinated(outcome.plan, sources, reference, outcome.glossary)
    return report


def aggregate(reports: Iterable[Report]) -> dict:
    """La tabella di un esperimento: micro, macro, comportamento, difetti e quante istanze reggono ogni numero."""
    items = list(reports)

    def mean(values: list[float | None]) -> float | None:
        known = [value for value in values if value is not None]
        return round(sum(known) / len(known), 4) if known else None

    behaved = [r.behaviour for r in items if r.behaviour]
    quality = [r.quality for r in items if r.quality]
    knowledge = [r.knowledge for r in items if r.knowledge]
    return {
        "instances": len(items),
        "failed": sum(bool(r.error) for r in items),
        "dimensions": summary(r.counts for r in items),
        "behaviour": {
            view: {name: mean([b[view][name] for b in behaved]) for name in ("tpr", "tnr", "f1", "balanced")}
            for view in ("strict", "projected")
        } if behaved else {},
        "undecided": sum(b[view]["undecided"] for b in behaved for view in ("strict", "projected")),
        "similarity": mean([r.similarity for r in items]),
        "quality": {name: mean([q[name] for q in quality]) for name in quality[0]} if quality else {},
        "knowledge": {
            name: mean([k.get(name) for k in knowledge]) for name in sorted({key for k in knowledge for key in k})
        },
    }
