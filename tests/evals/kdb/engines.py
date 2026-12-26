"""I motori di confronto di KD-M3, congelati. Non si migliorano: servono a misurare chi li supera.

Partono tutti dallo stesso piano estratto (`ProcessUnderstanding`) e finiscono
tutti nello stesso compilatore. Cambia solo chi decide la struttura:

| motore | struttura |
| --- | --- |
| `B0` | il prodotto di oggi: il compilatore sul piano cosi' com'e' |
| `B1` | i legami raccontati, ricongiunti e disegnati senza miner |
| `B2` | gli stessi legami letti dal miner di `main` al commit `MAIN_MINER` come casi raccontati |
| `B3` | come B2, col miner del ramo PDC al commit `PDC_MINER` |
| `oggi` | il piano cosi' com'e', col compilatore di questo checkout: non e' congelato |
| `frequenze` | come `B2` col miner di questo checkout, ma il percorso principale pesa di piu': controllo, non un candidato |
| `percorsi` | il miner dei log sui percorsi parziali cosi' come sono raccontati |
| `vincoli` | il miner esteso (KD-M5) sulle sole relazioni raccontate |
| `vincoli+percorsi` | lo stesso, unendo i pezzi scollegati con i percorsi parziali |
| `azioni` | come `oggi`, con ogni azione raccontata disegnata da sola: dice se il piano la conosce |

`B1` e `B2` vengono dall'esperimento `experiments/miner_interviste/prova.py`
(commit 31a31bbd) e ne riproducono i numeri. `B3` e' lo stesso codice di `B2`:
il miner si legge dal suo commit (`use_miner`), non dal checkout, che cambia.
"""

from __future__ import annotations

import heapq
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.process_understanding import (
    ProcessDecision,
    ProcessEvent,
    ProcessFlowEdge,
    ProcessUnderstanding,
)

if TYPE_CHECKING:
    from backend.eventlog.discovery import Block

MAIN_MINER = "05fc9fd2"
PDC_MINER = "10529f20"
MINERS = {"B2": MAIN_MINER, "B3": PDC_MINER}
CURRENT = "oggi"
ACTIONS = "azioni"
AS_PLANNED = {"B0", CURRENT, ACTIONS}
EXPERIMENTS = ("frequenze", "percorsi", "vincoli", "vincoli+percorsi")
#: Quante volte pesa il percorso principale in `frequenze`. E' inventato: serve solo a vedere se una quota finta cambia il disegno.
MAIN_WEIGHT = 8


def use_miner(eventlog: Path) -> None:
    """Fa leggere `backend.eventlog` da un'altra cartella (il ramo PDC). Va chiamata prima di `structure`."""
    import sys

    import backend.eventlog

    if any(name.startswith("backend.eventlog.") for name in sys.modules):
        raise RuntimeError("un miner e' gia' caricato in questo processo")
    backend.eventlog.__path__ = [str(eventlog)]


class Told:
    """Cio' che le interviste dicono sull'ordine: chi viene dopo chi, secondo il piano."""

    def __init__(self, plan: ProcessUnderstanding):
        self.plan = plan
        self.steps = {step.id: step for step in plan.steps}
        self.known = set(self.steps) | {e.id for e in plan.events} | {d.id for d in plan.decisions}
        self.next: dict[str, list[str]] = defaultdict(list)
        self.main = [node for node in (plan.main_success_path or plan.sequence) if node in self.known]
        for edge in plan.flow_edges:
            if edge.kind != "data":
                self.link(edge.source_id, edge.target_id)
        for decision in plan.decisions:
            for outcome in decision.outcome_details:
                self.link(decision.id, outcome.target_ref)
                self.link(decision.id, self.entrance(outcome.target_path_id or outcome.target_ref))
                self.link(outcome.target_ref, outcome.rejoins_at)
        for path in plan.alternative_paths:
            told = [node for node in path.sequence if node in self.known]
            for source, target in pairwise(told):
                self.link(source, target)
            if told:
                self.link(told[-1], path.rejoins_at)

    def entrance(self, path_id: str | None) -> str | None:
        """Il primo passo di un percorso alternativo, dopo la decisione che lo apre."""
        decisions = {decision.id for decision in self.plan.decisions}
        told = next((path.sequence for path in self.plan.alternative_paths if path.id == path_id), [])
        return next((node for node in told if node in self.known and node not in decisions), None)

    def link(self, source: str | None, target: str | None) -> None:
        if source in self.known and target in self.known and source != target and target not in self.next[source]:
            self.next[source].append(target)

    def arrivals(self) -> Counter[str]:
        return Counter(target for targets in self.next.values() for target in targets)

    def join_by_main_path(self) -> None:
        """Dove un racconto finisce e il percorso principale continua, si continua."""
        for source, target in pairwise(self.main):
            if not self.next[source] or not self.arrivals()[target]:
                self.link(source, target)

    def pieces(self) -> list[set[str]]:
        """I racconti che nessun legame unisce."""
        near = defaultdict(set)
        for source, targets in self.next.items():
            for target in targets:
                near[source].add(target)
                near[target].add(source)
        left, found = set(near), []
        while left:
            piece, stack = set(), [min(left)]
            while stack:
                node = stack.pop()
                if node not in piece:
                    piece.add(node)
                    stack.extend(near[node])
            found.append(piece)
            left -= piece
        return found

    def cases(self) -> Counter[tuple[str, ...]]:
        """Per ogni passaggio raccontato, il caso piu' normale che lo attraversa, dall'inizio alla fine."""
        usual = set(pairwise(self.main))
        arrivals = self.arrivals()
        nodes = {node for node, targets in self.next.items() if targets} | set(arrivals)
        starts = {node for node in nodes if not arrivals[node]} or set(self.main[:1])
        ends = {node for node in nodes if not self.next[node]}
        back = defaultdict(list)
        for source, targets in self.next.items():
            for target in targets:
                back[target].append(source)

        def cost(source: str, target: str) -> int:
            return 1 if (source, target) in usual else 10

        def route(start: str, goals: set[str], ways: dict[str, list[str]], forward: bool) -> list[str] | None:
            queue, seen = [(0, [start])], set()
            while queue:
                spent, path = heapq.heappop(queue)
                node = path[-1]
                if node in goals:
                    return path
                if node in seen:
                    continue
                seen.add(node)
                for other in ways[node]:
                    step = cost(node, other) if forward else cost(other, node)
                    heapq.heappush(queue, (spent + step, [*path, other]))
            return None

        told: Counter[tuple[str, ...]] = Counter()
        for source, targets in list(self.next.items()):
            for target in targets:
                # Un giro da cui il racconto non dice come si entra o si esce resta un caso a meta'.
                before = route(source, starts, back, False) or [source]
                after = route(target, ends, self.next, True) or [target]
                case = tuple(node for node in [*reversed(before), *after] if node in self.steps)
                if case:
                    told[case] = 1  # un racconto non dice quante volte succede
        return told


def first_steps(plan: ProcessUnderstanding, ways: dict[str, list[str]], node: str) -> set[str]:
    steps, found, seen, stack = {s.id for s in plan.steps}, set(), set(), [node]
    while stack:
        at = stack.pop()
        if at in steps:
            found.add(at)
        elif at not in seen:
            seen.add(at)
            stack.extend(ways[at])
    return found


def mined_plan(told: Told, mined: Block) -> ProcessUnderstanding:
    """Il percorso del miner, con ruoli, documenti e citazioni del piano di partenza."""
    from backend.eventlog.drawing import plan_of

    source = told.plan
    drawn = plan_of(mined, title=source.title)
    # Il miner del ramo del contest puo' disegnare lo stesso passo in due punti.
    original: dict[str, str] = {}
    steps = []
    for step in drawn.steps:
        again = sum(kept.label == told.steps[step.label].label for kept in steps)
        original[step.id] = f"{step.label}_{again + 1}" if again else step.label
        steps.append(told.steps[step.label].model_copy(update={"id": original[step.id]}))

    def rename(ref: str) -> str:
        return original.get(ref, ref)

    edges = [edge.model_copy(update={"source_id": rename(edge.source_id), "target_id": rename(edge.target_id),
                                     "label": ""}) for edge in drawn.flow_edges]
    ways = defaultdict(list)
    for edge in edges:
        ways[edge.source_id].append(edge.target_id)
    named = source.model_copy(update={"steps": steps, "flow_edges": edges, "events": drawn.events})
    decisions, taken = [], set()
    for gateway in drawn.decisions:
        if gateway.role == "split" and gateway.gateway_type == "exclusive":
            mine = set().union(*(first_steps(named, ways, target) for target in ways[gateway.id]))
            best = max((d for d in source.decisions if d.id not in taken),
                       key=lambda d: len(mine & first_steps(source, told.next, d.id)), default=None)
            if best is not None and len(mine & first_steps(source, told.next, best.id)) >= 2:
                taken.add(best.id)
                gateway = gateway.model_copy(update={"label": best.label, "question": best.question,
                                                     "actor_ids": best.actor_ids, "source_evidence": best.source_evidence})
                for edge in edges:
                    if edge.source_id == gateway.id:
                        reached = first_steps(named, ways, edge.target_id)
                        edge.label = next((o.label for o in best.outcome_details if o.target_ref
                                           and first_steps(source, told.next, o.target_ref) & reached), "")
        decisions.append(gateway)
    kept = {step.id for step in steps}
    return named.model_copy(update={
        "decisions": decisions, "alternative_paths": [], "loops": [], "boundaries": None, "structure": None,
        "main_success_path": [], "sequence": [],
        "exceptions": [e for e in source.exceptions if e.attached_to_step_id in kept],
    })


def joined_plan(told: Told) -> ProcessUnderstanding:
    """Il controllo: gli stessi legami dati al miner, disegnati senza miner."""
    source = told.plan
    arrivals = told.arrivals()
    kinds = {event.id: event.type for event in source.events}
    nodes = {node for node, targets in told.next.items() if targets} | set(arrivals)
    decisions = {d.id: d for d in source.decisions if d.id in nodes and len(told.next[d.id]) > 1}
    passing = {node for node in nodes if node not in told.steps and node not in decisions
               and (kinds.get(node) in {None, "start", "end"})}
    ways: dict[str, set[str]] = defaultdict(set)

    def onward(node: str, seen: frozenset[str] = frozenset()) -> set[str]:
        found: set[str] = set()
        for target in told.next[node]:
            if target not in passing:
                found.add(target)
            elif target not in seen:
                found |= onward(target, seen | {target}) or {"fine"}
        return found

    kept = sorted(nodes - passing)
    for node in kept:
        ways[node] = onward(node) or {"fine"}
    entered = Counter(target for targets in ways.values() for target in targets)
    ways["inizio"] = {node for node in kept if not entered[node]} or {kept[0]}
    entered.update(ways["inizio"])
    extra, edges = [], []
    into = {node: node for node in [*kept, "fine"]}
    for node in into:
        if entered[node] > 1:
            into[node] = f"unisce_{node}"
            extra.append(ProcessDecision(id=into[node], label="", role="join"))
            edges.append((into[node], node))
    for node, targets in ways.items():
        leaving = node
        if len(targets) > 1 and node not in decisions:
            leaving = f"divide_{node}"
            extra.append(ProcessDecision(id=leaving, label=""))
            edges.append((node, leaving))
        edges.extend((leaving, into[target]) for target in sorted(targets))
    return source.model_copy(update={
        "steps": [step for step in source.steps if step.id in kept],
        "events": [e for e in source.events if e.id in kept]
        + [ProcessEvent(id="inizio", label="Inizio", type="start"), ProcessEvent(id="fine", label="Fine", type="end")],
        "decisions": [*decisions.values(), *extra],
        "flow_edges": [ProcessFlowEdge(id=f"f{n}", source_id=a, target_id=b, label="") for n, (a, b) in enumerate(edges)],
        "alternative_paths": [], "loops": [], "boundaries": None, "structure": None, "main_success_path": [], "sequence": [],
    })


def action_by_action(plan: ProcessUnderstanding) -> ProcessUnderstanding:
    """Lo stesso piano, con le azioni al posto dell'attivita' che le riunisce. La prima tiene l'id dell'attivita'."""
    chains = {step.id: [step.id, *(f"{step.id}__{n}" for n in range(2, len(step.actions) + 1))] for step in plan.steps}

    def spread(refs: list[str]) -> list[str]:
        return [one for ref in refs for one in chains.get(ref, [ref])]

    steps = [
        step.model_copy(update={"id": ref, "label": action.label, "source_evidence": action.source_evidence, "actions": []})
        for step in plan.steps if step.actions
        for ref, action in zip(chains[step.id], step.actions, strict=True)
    ]
    single = [step for step in plan.steps if not step.actions]
    order = {ref: place for place, ref in enumerate(spread([step.id for step in plan.steps]))}
    inside = [
        ProcessFlowEdge(id=f"{after}__in", source_id=one, target_id=after, label="")
        for chain in chains.values() for one, after in pairwise(chain)
    ]
    leaving = [edge.model_copy(update={"source_id": chains.get(edge.source_id, [edge.source_id])[-1]}) for edge in plan.flow_edges]
    return plan.model_copy(update={
        "steps": sorted([*single, *steps], key=lambda step: order[step.id]),
        "flow_edges": [*leaving, *inside],
        "sequence": spread(plan.sequence),
        "main_success_path": spread(plan.main_success_path),
        "alternative_paths": [path.model_copy(update={"sequence": spread(path.sequence)}) for path in plan.alternative_paths],
        "loops": [loop.model_copy(update={"repeated_steps": spread(loop.repeated_steps)}) for loop in plan.loops],
    })


def structure(plan: ProcessUnderstanding, engine: str) -> ProcessUnderstanding:
    """Il piano con la struttura decisa da quel motore."""
    if engine == ACTIONS:
        return action_by_action(plan)
    if engine in EXPERIMENTS:
        told = Told(plan)
        return mined_plan(told, _experiment(told, engine))
    if engine in AS_PLANNED:
        return plan
    told = Told(plan)
    told.join_by_main_path()
    return joined_plan(told) if engine == "B1" else mined_plan(told, _from_cases(told))


def _from_cases(told: Told) -> Block:
    return _miner(told.cases())


def _miner(cases: Counter[tuple[str, ...]]) -> Block:
    from backend.eventlog.adaptive import discover_adaptive

    return discover_adaptive(cases)


def _experiment(told: Told, engine: str) -> Block:
    """Gli esperimenti di KD-M5. La struttura non dipende da chi sostiene una relazione: le fonti non servono."""
    from backend.agents.plan_provenance import verify_plan_provenance
    from backend.behaviour.described import described
    from backend.eventlog.told import discover_told

    if engine == "frequenze":
        usual = set(pairwise(told.main))
        return _miner(Counter({case: times * (MAIN_WEIGHT if set(pairwise(case)) <= usual else 1)
                               for case, times in told.cases().items()}))
    behaviour = described(told.plan, [], verify_plan_provenance(told.plan, []))
    if engine == "percorsi":
        return _miner(Counter(steps for trace in behaviour.traces if (steps := tuple(s for s in trace.steps if s in told.steps))))
    return discover_told(behaviour, join=engine == "vincoli+percorsi").block


def draw(plan: ProcessUnderstanding, name: str, engine: str) -> str:
    """Il BPMN di quel motore, con il compilatore del prodotto."""
    drawn = structure(plan, engine)
    if engine in AS_PLANNED:
        return _compile(drawn, name)
    # Nato dalle fonti e non da un modello gia' disegnato: corsie e pool come nel prodotto di oggi.
    with patch.object(ProcessUnderstanding, "has_structure", True):
        return _compile(drawn, name)


def _compile(plan: ProcessUnderstanding, name: str) -> str:
    return semantic_model_to_bpmn_xml(build_bpmn_semantic_model(process_id="P", process_name=name, process=plan))
