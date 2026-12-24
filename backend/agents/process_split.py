"""Riconosce quando un lavoro solo e' in realta' piu' processi, e propone dove dividerlo.

La dimensione non basta: un processo lungo dentro un ufficio resta uno, diviso in
fasi. Si propone di dividere quando il lavoro passa di mano, cioe' quando fasi
vicine sono guidate da unita' diverse. Il conto si fa sul piano gia' letto, senza
chiamare il modello: stesso piano, stessa proposta. Decide sempre il consulente.
"""

from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field

from backend.process_understanding import ProcessPhase, ProcessUnderstanding

# Sotto tre passaggi non c'e' un processo da aprire in una scheda sua.
_FEWEST_STEPS = 3
_NOT_A_UNIT = {"system", "external_party", "organization"}


class ProposedProcess(BaseModel):
    """Un processo che potrebbe stare da solo, con chi lo guida e cosa comprende."""

    id: str
    name: str
    unit: str
    phase_ids: list[str]
    step_ids: list[str]


class ProposedHandoff(BaseModel):
    """Il lavoro passa da un processo all'altro; `returns` se torna a uno precedente."""

    from_id: str
    to_id: str
    passages: int
    returns: bool


class SplitProposal(BaseModel):
    recommended: Literal["separate", "single"]
    reason: str
    processes: list[ProposedProcess] = Field(default_factory=list)
    handoffs: list[ProposedHandoff] = Field(default_factory=list)


def propose_split(plan: ProcessUnderstanding) -> SplitProposal:
    """La proposta per questo piano: un processo solo, o piu' processi con i loro passaggi di mano."""
    phases = plan.structure.phases if plan.structure else []
    if not phases:
        return _single("Il lavoro si legge in un disegno solo.")
    leaders = _leading_units(plan, phases)
    groups: list[list[int]] = []
    for index, phase in enumerate(phases):
        # Una fase di pochi passaggi, o senza un'unita' che la guidi, resta con quella prima.
        follows = groups and (leaders[index] in {None, leaders[groups[-1][0]]} or len(phase.step_ids) < _FEWEST_STEPS)
        if follows:
            groups[-1].append(index)
        else:
            groups.append([index])
    if len(groups) < 2:
        return _single("Il lavoro resta nella stessa unità dall'inizio alla fine.")

    processes = [
        ProposedProcess(
            id=phases[group[0]].id,
            name=_name([phases[index] for index in group]),
            unit=leaders[group[0]] or "",
            phase_ids=[phases[index].id for index in group],
            step_ids=[step for index in group for step in phases[index].step_ids],
        )
        for group in groups
    ]
    units = list(dict.fromkeys(process.unit for process in processes if process.unit))
    return SplitProposal(
        recommended="separate",
        reason=f"Il lavoro passa fra {len(units)} unità diverse: {', '.join(units)}.",
        processes=processes,
        handoffs=_handoffs(plan, processes),
    )


def _single(reason: str) -> SplitProposal:
    return SplitProposal(recommended="single", reason=reason)


def _name(phases: list[ProcessPhase]) -> str:
    """Il nome della fase con piu' lavoro: gia' scritto in parole dell'azienda, e facile da cambiare."""
    return max(phases, key=lambda phase: len(phase.step_ids)).label


def _leading_units(plan: ProcessUnderstanding, phases: list[ProcessPhase]) -> list[str | None]:
    """Per ogni fase l'unita' interna che svolge piu' passaggi, contata una volta per passaggio."""
    kinds = {actor.id: actor.kind for actor in plan.actors}
    names = {actor.id: actor.label for actor in plan.actors if actor.kind not in _NOT_A_UNIT}
    for role in plan.structure.roles if plan.structure else []:
        for actor_id in role.actor_ids:
            if role.external:
                names.pop(actor_id, None)
            elif kinds.get(actor_id) not in _NOT_A_UNIT:
                names[actor_id] = role.label
    steps = {step.id: step for step in plan.steps}
    leaders: list[str | None] = []
    for phase in phases:
        work: Counter[str] = Counter()
        for step_id in phase.step_ids:
            step = steps.get(step_id)
            work.update({names[actor] for actor in (step.actor_ids if step else []) if actor in names})
        # A pari lavoro decide il nome: la proposta non deve cambiare da una volta all'altra.
        leaders.append(min(work, key=lambda unit: (-work[unit], unit)) if work else None)
    return leaders


def _handoffs(plan: ProcessUnderstanding, processes: list[ProposedProcess]) -> list[ProposedHandoff]:
    """I passaggi di mano fra processi, seguendo il lavoro anche attraverso decisioni ed eventi."""
    place = {step: index for index, process in enumerate(processes) for step in process.step_ids}
    onward: dict[str, list[str]] = {}
    for edge in plan.flow_edges:
        onward.setdefault(edge.source_id, []).append(edge.target_id)
    found: Counter[tuple[int, int]] = Counter()
    for step, source in place.items():
        seen: set[str] = set()
        queue = list(onward.get(step, []))
        while queue:
            node = queue.pop()
            if node in seen:
                continue
            seen.add(node)
            if node not in place:
                queue += onward.get(node, [])
            elif place[node] != source:
                found[source, place[node]] += 1
    return [
        ProposedHandoff(from_id=processes[a].id, to_id=processes[b].id, passages=count, returns=b < a)
        for (a, b), count in sorted(found.items())
    ]
