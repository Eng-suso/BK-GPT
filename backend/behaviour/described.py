"""Dal piano alle prove: che cosa le fonti hanno detto del comportamento, e che cosa invece e' dedotto.

Il piano resta la sola conoscenza. Qui si legge e basta, senza modelli: stesso piano e stesse fonti, stesse prove.

Una freccia del piano dice «dopo», quasi mai «subito dopo»: diventa ``precedes``. E' **dichiarata** solo se il passaggio
che cita parla di tutti e due gli elementi. Se ne nomina uno, l'ordine viene da come e' stato raccontato: e' dedotto.

Una freccia che torna su un passo gia' fatto non dice «dopo»: apre un giro (``returns``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from itertools import combinations, pairwise

from backend.agents.plan_coherence import reachable
from backend.agents.plan_provenance import ConsultantDecision, ElementProvenance, ProvenanceReport
from backend.behaviour.evidence import (
    UNKNOWN,
    Activity,
    Behaviour,
    Exceptional,
    Gap,
    Loop,
    Passage,
    Relation,
    Standing,
    Touch,
    Trace,
    weighed,
)
from backend.memory.provenance import FoldedText
from backend.process_understanding import ProcessDecision, ProcessUnderstanding, RelationKind, open_unknowns

#: Che cosa dice una diramazione dei suoi rami. Le altre (inclusiva, complessa) non dicono ne' l'una ne' l'altra cosa.
_BRANCHES: dict[str, RelationKind] = {"exclusive": "exclusive", "event_based": "exclusive", "parallel": "parallel"}
#: La scelta del consulente vale piu' delle fonti, nei due versi.
_CHOSEN: dict[ConsultantDecision, Standing] = {"confirmed": "confirmed", "rejected": "contradicted"}


def described(plan: ProcessUnderstanding, sources: Sequence[dict], report: ProvenanceReport) -> Behaviour:
    """Le prove di un piano.

    Args:
        plan: Il piano, che resta com'e'.
        sources: Le fonti con il testo intero (``id``, ``content``).
        report: Il piano confrontato con le stesse fonti, con le scelte del consulente.
    """
    reader = _Reader(plan, sources, report)
    loops = tuple(Loop(tuple(loop.repeated_steps), loop.condition, loop.exit_condition) for loop in plan.loops)
    # Cio' che si annulla si puo' rifare: fra i due si passa nei due versi.
    redone = tuple(Loop((step.compensates_step_id, step.id), None, None) for step in plan.steps if step.compensates_step_id)
    return Behaviour(
        activities=tuple(reader.activities()),
        relations=weighed(reader.relations(), (*loops, *redone)),
        traces=tuple(reader.traces()),
        loops=loops,
        exceptions=tuple(
            Exceptional(one.id, one.label, one.attached_to_step_id, one.handling if one.is_defined else None) for one in plan.exceptions
        ),
        touches=tuple(
            touch
            for step in plan.steps
            for touch in (
                *(Touch(step.id, name, "input") for name in step.inputs),
                *(Touch(step.id, name, "output") for name in step.outputs),
            )
        ),
        gaps=(
            *(Gap(one.question, one.grounded_in or "") for one in open_unknowns(plan)),
            *(Gap(f"Come si gestisce «{one.label}»?", one.label) for one in plan.exceptions if not one.is_defined),
        ),
    )


class _Reader:
    def __init__(self, plan: ProcessUnderstanding, sources: Sequence[dict], report: ProvenanceReport) -> None:
        self.plan = plan
        self._texts = {str(one.get("id") or ""): FoldedText(one.get("content")) for one in sources}
        self._judged = {(one.kind, one.element_id): one for one in report.elements}
        self._steps = {step.id for step in plan.steps}
        quotes = {one.id: one.source_evidence for group in (plan.steps, plan.events, plan.decisions) for one in group}
        self._passages = {ref: self._found(said) for ref, said in quotes.items()}
        #: Le azioni di ogni attivita' che ne riunisce piu' di una, con il loro posto nell'attivita'.
        self._actions = {
            step.id: [(f"{step.id}/{place}", action.label) for place, action in enumerate(step.actions, 1)] for step in plan.steps if step.actions
        }
        for step in plan.steps:
            self._passages |= {f"{step.id}/{place}": self._found(action.source_evidence) for place, action in enumerate(step.actions, 1)}
        self._following: defaultdict[str, set[str]] = defaultdict(set)
        for edge in plan.flow_edges:
            self._following[edge.source_id].add(edge.target_id)
        #: Le frecce del piano piu' quelle che stanno solo negli esiti delle decisioni.
        self._onward = {one: set(targets) for one, targets in self._following.items()}
        for decision in plan.decisions:
            for outcome in decision.outcome_details:
                if outcome.target_ref and outcome.target_ref != decision.id:
                    self._onward.setdefault(decision.id, set()).add(outcome.target_ref)
        self._returns = self._going_back()

    def _found(self, quotes: Iterable[str]) -> tuple[Passage, ...]:
        """Dove stanno le citazioni nelle fonti. Una che non si trova non e' una prova."""
        return tuple(
            Passage(source, span[0], span[1], text.text[span[0] : span[1]])
            for quote in dict.fromkeys(quotes)
            for source, text in self._texts.items()
            if (span := text.locate(quote)) is not None
        )

    def _going_back(self) -> set[tuple[str, str]]:
        """Le frecce che tornano su un elemento da cui si e' passati per arrivare li'.

        Si cammina dall'inizio seguendo per primo il percorso principale. Due frecce opposte fra gli stessi due elementi,
        senza condizione e fuori da un ciclo dichiarato, non sono un giro: sono due racconti che non vanno d'accordo.
        """
        usual = set(pairwise(self.plan.main_success_path))
        onward = {one: iter(sorted(targets, key=lambda target: ((one, target) not in usual, target))) for one, targets in self._onward.items()}
        entered = {target for targets in self._onward.values() for target in targets}
        starts = (event.id for event in self.plan.events if event.type == "start")
        found: set[tuple[str, str]] = set()
        seen: set[str] = set()
        for start in (*starts, *self.plan.main_success_path[:1], *(one for one in self._onward if one not in entered), *self._onward):
            walk = [] if start in seen else [start]
            seen.add(start)
            while walk:
                here = walk[-1]
                target = next(onward.get(here, iter(())), None)
                if target is None:
                    walk.pop()
                elif target in walk:
                    if not self._told_both_ways(here, target):
                        found.add((here, target))
                elif target not in seen:
                    seen.add(target)
                    walk.append(target)
        return found

    def _told_both_ways(self, one: str, other: str) -> bool:
        if one not in self._onward.get(other, ()) or {one, other} & {decision.id for decision in self.plan.decisions}:
            return False
        pair = {one, other}
        return not any(pair <= set(loop.repeated_steps) for loop in self.plan.loops) and not any(
            edge.condition for edge in self.plan.flow_edges if {edge.source_id, edge.target_id} == pair
        )

    def activities(self) -> Iterator[Activity]:
        for step in self.plan.steps:
            yield Activity(
                ref=step.id,
                label=step.label,
                origin="described",
                standing=_standing_of(self._judged.get(("step", step.id))),
                presence=step.presence,
                frequency=step.frequency or UNKNOWN,
                passages=self._passages[step.id],
            )
            for ref, label in self._actions.get(step.id, ()):
                passages = self._passages[ref]
                yield Activity(ref, label, "described", _said_by(passages), passages=passages, part_of=step.id)

    def relations(self) -> Iterator[Relation]:
        for said in self.plan.relations:
            passages = self._found(said.source_evidence)
            yield Relation(
                said.source_id, said.target_id, said.kind, "described", _said_by(passages),
                said.condition, said.frequency or UNKNOWN, passages,
            )
        yield from self._arrows()
        for actions in self._actions.values():
            for (one, _), (after, _) in pairwise(actions):
                yield self._relation(one, after, "precedes", tuple(mine for mine in self._passages[one] if mine in self._passages[after]))
        for step in self.plan.steps:
            if step.compensates_step_id in self._steps:
                # Si annulla solo cio' che e' gia' successo.
                yield self._relation(step.compensates_step_id, step.id, "precedes", self._passages[step.id])
        for decision in self.plan.decisions:
            yield from self._branches(decision)

    def _arrows(self) -> Iterator[Relation]:
        drawn: set[tuple[str, str]] = set()
        # I rami di un parallelo partono tutti: il loro nome non e' una condizione.
        cases = {
            (decision.id, outcome.target_ref): outcome.condition or outcome.label
            for decision in self.plan.decisions if decision.gateway_type != "parallel"
            for outcome in decision.outcome_details
        }
        for edge in self.plan.flow_edges:
            if edge.kind != "sequence" or edge.source_id == edge.target_id:
                continue
            drawn.add((edge.source_id, edge.target_id))
            judged = self._judged.get(("flow", edge.id))
            yield self._relation(
                edge.source_id, edge.target_id, "precedes", self._found(edge.source_evidence),
                edge.condition or cases.get((edge.source_id, edge.target_id)),
                chosen=judged.consultant_decision if judged else None,
            )
        for decision in self.plan.decisions:
            for outcome in decision.outcome_details:
                if outcome.target_ref and outcome.target_ref != decision.id and (decision.id, outcome.target_ref) not in drawn:
                    drawn.add((decision.id, outcome.target_ref))
                    yield self._relation(
                        decision.id, outcome.target_ref, "precedes", self._found(outcome.source_evidence),
                        cases.get((decision.id, outcome.target_ref)),
                    )

    def _branches(self, decision: ProcessDecision) -> Iterator[Relation]:
        """Gli esiti di una scelta si escludono, i rami di un parallelo si sovrappongono.

        Fra due esiti che portano uno all'altro non si esclude niente: uno dei due salta un tratto.
        """
        kind = _BRANCHES.get(decision.gateway_type)
        if kind is None:
            return
        said = (*decision.source_evidence, *(quote for one in decision.outcome_details for quote in one.source_evidence))
        targets = [ref for ref in dict.fromkeys(one.target_ref for one in decision.outcome_details) if ref]
        apart = {
            (one, other): None
            for left, right in combinations(targets, 2)
            for one in self._first_steps(left)
            for other in self._first_steps(right)
            if other not in reachable(self._following, one) and one not in reachable(self._following, other)
        }
        for one, other in apart:
            yield self._relation(one, other, kind, self._found(said))

    def _first_steps(self, ref: str) -> list[str]:
        """Le prime attivita' che si incontrano da un elemento, anche dopo un evento o un'altra decisione."""
        through = {node: targets - self._steps for node, targets in self._following.items()}
        met = {ref} if ref in self._steps else {
            target for node in reachable(through, ref) for target in self._following.get(node, ()) if target in self._steps
        }
        return sorted(met)

    def _relation(
        self, source: str, target: str, kind: RelationKind, passages: tuple[Passage, ...], condition: str | None = None, *, chosen: ConsultantDecision | None = None
    ) -> Relation:
        about_both = tuple(
            one for one in passages if all(any(one.touches(mine) for mine in self._passages.get(ref, ())) for ref in (source, target))
        )
        standing = _CHOSEN[chosen] if chosen else _said_by(about_both)
        returns = kind == "precedes" and (source, target) in self._returns
        return Relation(source, target, kind, "described", standing, condition, UNKNOWN, passages, returns)

    def traces(self) -> Iterator[Trace]:
        """I percorsi raccontati. Quello principale e' intero solo se va da un inizio a una fine del processo."""
        kinds = {event.id: event.type for event in self.plan.events}
        path = tuple(self.plan.main_success_path)
        if path:
            whole = kinds.get(path[0]) == "start" and kinds.get(path[-1]) == "end"
            yield Trace(path, complete=whole, origin="described")
        for other in self.plan.alternative_paths:
            if other.sequence:
                yield Trace(tuple(other.sequence), complete=False, origin="described", condition=other.trigger_or_condition)


def _said_by(passages: tuple[Passage, ...]) -> Standing:
    voices = {one.source for one in passages}
    return "confirmed" if len(voices) > 1 else "declared" if voices else "inferred"


def _standing_of(judged: ElementProvenance | None) -> Standing:
    if judged is None:
        return "inferred"
    if judged.consultant_decision:
        return _CHOSEN[judged.consultant_decision]
    if len(judged.corroborating_sources) > 1:
        return "confirmed"
    return "declared" if judged.status in ("verified", "paraphrased") else "inferred"
