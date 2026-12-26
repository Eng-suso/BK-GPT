"""Un processo grande si legge per fasi: ogni fase e' un sottoprocesso che si apre.

Il compilatore produce il processo intero su un piano solo. Oltre una certa
dimensione quel disegno non lo legge nessuno: qui diventa una vista d'insieme -
una casella per fase, con cio' che passa dall'una all'altra - e un disegno per
fase, con i passaggi, le decisioni e i soli ruoli che ci lavorano.

E' una trasformazione del grafo, non un riassunto: ogni passaggio, evento e
decisione resta, dentro la sua fase. Un collegamento che attraversa il confine
di una fase diventa una fine nella fase che lo lascia, un collegamento nella
vista d'insieme e un inizio nella fase che lo riceve (BPMN 2.0, 10.3.5: un
sottoprocesso ha un solo inizio senza evento e finisce quando finiscono i suoi
percorsi). Quando una fase puo' finire in piu' modi, nella vista d'insieme la
segue la decisione che li distingue.

Nessun giudizio sul contenuto: quali passaggi stanno insieme lo dice il piano
(`ProcessStructure`, `agents/plan_structure.py`); senza, i passaggi si dividono
nei punti in cui il flusso ha meno fili.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import pairwise

from backend.bpmn._helpers import json_documentation, xml_id
from backend.bpmn.models import (
    BPMNFlowNode,
    BPMNLane,
    BPMNMessageFlow,
    BPMNSemanticModel,
    BPMNSequenceFlow,
)
from backend.process_understanding import ProcessPhase, ProcessUnderstanding

# Un modello va scomposto prima dei 50 elementi (Mendling, Reijers, van der Aalst,
# "Seven process modeling guidelines", G7). DeliR si ferma a 30: un ciclo passivo
# di 40 elementi e' gia' largo sei schermi, e il consulente lo legge a fasi.
MAX_ELEMENTS_IN_ONE_VIEW = 30
# Un disegno resta leggibile con poche corsie: oltre, i ruoli che lavorano meno
# condividono l'ultima, e il nome di chi fa ogni passaggio resta sul passaggio.
MAX_LANES_IN_ONE_VIEW = 8

_MIN_PHASES, _MAX_PHASES, _STEPS_PER_PHASE = 3, 9, 12
_SPLITS_THAT_RUN_TOGETHER = frozenset({"parallelGateway", "inclusiveGateway", "complexGateway"})

WORDS = {
    "it": {
        "phase": "Fase {index}: {first}",
        "done": "Fase conclusa",
        "closed": "Il processo si chiude qui",
        "how": "Come prosegue dopo «{phase}»?",
        "where": "Da dove riprende il lavoro?",
        "goes_to": "Prosegue in «{phase}»",
        "comes_from": "Arriva da «{phase}»",
        "first_time": "Prima volta",
        "elsewhere": "Riprende un'altra fase",
        "which": "Quale fase riprende il lavoro?",
        "begin": "Inizio fase",
        "others": "Altri ruoli",
        "and_more": "{names} e altri {count}",
        "begins": "Inizio del processo",
        "finished": "Processo concluso",
        "to_place": "Dopo quale attività avvengono questi passaggi? {steps}",
        "to_place_affects": "Passaggi raccontati nelle interviste che il disegno non colloca ancora.",
    },
    "en": {
        "phase": "Phase {index}: {first}",
        "done": "Phase completed",
        "closed": "The process ends here",
        "how": "What happens after “{phase}”?",
        "where": "Where does the work resume?",
        "goes_to": "Continues in “{phase}”",
        "comes_from": "Coming from “{phase}”",
        "first_time": "First time",
        "elsewhere": "Another phase takes over",
        "which": "Which phase takes over?",
        "begin": "Phase start",
        "others": "Other roles",
        "and_more": "{names} and {count} more",
        "begins": "Process start",
        "finished": "Process completed",
        "to_place": "Which activity do these steps follow? {steps}",
        "to_place_affects": "Steps told in the interviews that the drawing does not place yet.",
    },
}


def fold_into_phases(model: BPMNSemanticModel, process: ProcessUnderstanding, used_ids: set[str]) -> None:
    """Divide in fasi un modello troppo grande per una vista sola; gli altri restano com'erano.

    Args:
        model: Il modello compilato, su un piano solo. Viene modificato.
        process: Il piano, con le fasi quando ci sono.
        used_ids: Gli id gia' assegnati nel modello.
    """
    on_one_sheet = process.structure is not None and process.structure.detail == "steps"
    if len(model.flowNodes) > MAX_ELEMENTS_IN_ONE_VIEW and not on_one_sheet:
        fold = PhaseFold(model, process, used_ids)
        fold.run()
    bound_lanes(model, process, used_ids)


def bound_lanes(model: BPMNSemanticModel, process: ProcessUnderstanding, used_ids: set[str]) -> None:
    """Al piu' `MAX_LANES_IN_ONE_VIEW` corsie per disegno; i ruoli con meno lavoro condividono l'ultima.

    Chi svolge ogni passaggio resta scritto sul passaggio (`owner`): la corsia
    comune dice che sono piu' ruoli, non che siano lo stesso.
    """
    by_view: dict[tuple[str | None, str | None], list[BPMNLane]] = defaultdict(list)
    for lane in model.lanes:
        by_view[(lane.processId, lane.parentId)].append(lane)
    nodes = {node.id: node for node in model.flowNodes}
    for (process_id, parent_id), lanes in by_view.items():
        if len(lanes) <= MAX_LANES_IN_ONE_VIEW:
            continue
        busiest = sorted(range(len(lanes)), key=lambda index: (-len(lanes[index].flowNodeRefs), index))
        shared = [lanes[index] for index in sorted(busiest[MAX_LANES_IN_ONE_VIEW - 1:])]
        common = BPMNLane(
            id=xml_id(f"{parent_id or model.id}_other_roles", "Lane", used_ids),
            name=WORDS[process.language]["others"],
            processId=process_id,
            parentId=parent_id,
            flowNodeRefs=[ref for lane in shared for ref in lane.flowNodeRefs],
            sourceRefs=[ref for lane in shared for ref in lane.sourceRefs],
        )
        for ref in common.flowNodeRefs:
            nodes[ref].laneId = common.id
        dropped = {lane.id for lane in shared}
        position = model.lanes.index(shared[0])
        model.lanes.insert(position, common)
        model.lanes = [lane for lane in model.lanes if lane.id not in dropped]


@dataclass
class _Exit:
    """Un modo di lasciare una fase: verso quale punto, e per quali collegamenti."""

    target_scope: str
    target: str
    flows: list[BPMNSequenceFlow] = field(default_factory=list)
    name: str = ""
    # Il nome e' l'esito che la decide, non soltanto dove porta.
    decided: bool = False


class PhaseFold:
    """Il lavoro di `fold_into_phases` su un modello."""

    def __init__(self, model: BPMNSemanticModel, process: ProcessUnderstanding, used_ids: set[str]) -> None:
        self.model = model
        self.process = process
        self.used_ids = used_ids
        self.words = WORDS[process.language]
        self.nodes = {node.id: node for node in model.flowNodes}
        self.scope: dict[str, str] = {}
        self.label: dict[str, str] = {}
        # Le fini dei rami paralleli che non tornano nel percorso: chiudono quel
        # ramo, non la fase.
        self.side_ends: set[str] = set()
        #: Solo il disegno ha una vista d'insieme dove far incontrare le fasi: chi divide in processi no.
        self.joins_in_overview = False

    # --- quali passaggi in quale fase ---------------------------------------

    def scopes(self) -> dict[str, str]:
        """La fase dichiarata di ogni nodo, senza toccare il disegno; vuota per inizio, fini e cio' che nessuna tocca."""
        self._pair_links_as_flows()
        self._index()
        phases = self._declared_phases()
        self.label = {phase.id: phase.label for phase in phases}
        self._place_nodes({step_id: phase.id for phase in phases for step_id in phase.step_ids})
        self._keep_together_what_runs_together()
        return self.scope

    def run(self) -> None:
        self._pair_links_as_flows()
        self._index()
        phases = self._declared_phases() or self._phases_by_flow()
        if len(phases) < 2:
            return
        self.label = {phase.id: phase.label for phase in phases}
        self.joins_in_overview = True
        step_scope = {step_id: phase.id for phase in phases for step_id in phase.step_ids}
        self._place_nodes(step_scope)
        self._keep_together_what_runs_together()
        self._dissolve_thin_phases()
        order = [phase.id for phase in phases if phase.id in set(self.scope.values())]
        if len(order) < 2:
            return
        self._build(order)

    def _index(self) -> None:
        self.out: dict[str, list[BPMNSequenceFlow]] = defaultdict(list)
        self.into: dict[str, list[BPMNSequenceFlow]] = defaultdict(list)
        for flow in self.model.sequenceFlows:
            self.out[flow.sourceRef].append(flow)
            self.into[flow.targetRef].append(flow)
        self.boundaries: dict[str, list[str]] = defaultdict(list)
        for node in self.model.flowNodes:
            if node.attachedToRef:
                self.boundaries[node.attachedToRef].append(node.id)

    def _pair_links_as_flows(self) -> None:
        """Una coppia di link e' un collegamento disegnato in due pezzi: torna uno solo.

        Serve a scavalcare un disegno troppo grande, e la divisione in fasi toglie
        il motivo; lasciata a cavallo di due sottoprocessi non sarebbe valida.
        """
        def key(node: BPMNFlowNode) -> str:
            return " ".join((node.name or "").split()).casefold()

        links = [node for node in self.model.flowNodes if node.eventDefinition == "link"]
        catches = {key(node): node for node in links if node.type == "intermediateCatchEvent"}
        gone: set[str] = set()
        for throw in links:
            catch = catches.get(key(throw)) if throw.type == "intermediateThrowEvent" else None
            if catch is None:
                continue
            onward = next((flow for flow in self.model.sequenceFlows if flow.sourceRef == catch.id), None)
            if onward is None:
                continue
            for flow in self.model.sequenceFlows:
                if flow.targetRef == throw.id:
                    flow.targetRef = onward.targetRef
            gone |= {throw.id, catch.id}
        if gone:
            self.model.flowNodes = [node for node in self.model.flowNodes if node.id not in gone]
            self.model.sequenceFlows = [
                flow for flow in self.model.sequenceFlows if not {flow.sourceRef, flow.targetRef} & gone
            ]
            self.nodes = {node.id: node for node in self.model.flowNodes}

    def _step_nodes(self) -> dict[str, str]:
        """Il nodo di ogni passaggio che sta sul flusso."""
        found: dict[str, str] = {}
        for node in self.model.flowNodes:
            if self._detached(node):
                continue
            for ref in node.sourceRefs:
                kind, _, item = ref.partition(":")
                if kind == "steps":
                    found.setdefault(item, node.id)
        return found

    @staticmethod
    def _detached(node: BPMNFlowNode) -> bool:
        return node.triggeredByEvent or node.isForCompensation

    def _declared_phases(self) -> list[ProcessPhase]:
        """Le fasi del piano, con ogni passaggio in una sola; un passaggio nuovo segue chi lo precede."""
        structure = self.process.structure
        if structure is None or len(structure.phases) < 2:
            return []
        on_flow = self._step_nodes()
        taken: dict[str, str] = {}
        for phase in structure.phases:
            for step_id in phase.step_ids:
                if step_id in on_flow:
                    taken.setdefault(step_id, phase.id)
        if not taken:
            return []
        node_phase = {on_flow[step_id]: phase_id for step_id, phase_id in taken.items()}
        for step_id, node_id in on_flow.items():
            if step_id not in taken:
                taken[step_id] = self._nearest(node_id, node_phase) or structure.phases[0].id
        steps: dict[str, list[str]] = defaultdict(list)
        for step_id, phase_id in taken.items():
            steps[phase_id].append(step_id)
        return [
            phase.model_copy(update={"step_ids": steps[phase.id]}) for phase in structure.phases if steps[phase.id]
        ]

    def _nearest(self, node_id: str, known: dict[str, str]) -> str | None:
        """La fase del passaggio piu' vicino, cercando prima all'indietro."""
        for edges, end in ((self.into, "sourceRef"), (self.out, "targetRef")):
            seen, queue = {node_id}, deque([node_id])
            while queue:
                current = queue.popleft()
                if current in known:
                    return known[current]
                host = self.nodes[current].attachedToRef if edges is self.into else None
                for other in [getattr(flow, end) for flow in edges[current]] + ([host] if host else []):
                    if other not in seen:
                        seen.add(other)
                        queue.append(other)
        return None

    def _phases_by_flow(self) -> list[ProcessPhase]:
        """Fasi senza un giudizio sul contenuto: tagli nei punti in cui passano meno collegamenti."""
        step_of = {node_id: step_id for step_id, node_id in self._step_nodes().items()}
        order = [node_id for node_id in self._flow_order() if node_id in step_of]
        if len(order) < _MIN_PHASES * 2:
            return []
        count = min(_MAX_PHASES, max(_MIN_PHASES, round(len(order) / _STEPS_PER_PHASE)))
        position = {node_id: index for index, node_id in enumerate(order)}
        crossing = [0] * (len(order) + 1)
        for source in order:
            for target in self._next_steps(source, set(step_of)):
                low, high = sorted((position[source], position[target]))
                for cut in range(low + 1, high + 1):
                    crossing[cut] += 1
        cuts = _cheapest_cuts(crossing, count)
        labels = {step.id: step.label for step in self.process.steps}
        return [
            ProcessPhase(
                id=f"phase_{index}",
                label=self.words["phase"].format(index=index, first=labels.get(step_of[order[start]], "")),
                step_ids=[step_of[node_id] for node_id in order[start:end]],
            )
            for index, (start, end) in enumerate(zip([0, *cuts], [*cuts, len(order)], strict=True), start=1)
        ]

    def _successors(self, node_id: str) -> list[str]:
        return [flow.targetRef for flow in self.out[node_id]] + self.boundaries[node_id]

    def _next_steps(self, node_id: str, steps: set[str]) -> set[str]:
        found: set[str] = set()
        seen, queue = {node_id}, deque(self._successors(node_id))
        while queue:
            current = queue.popleft()
            if current in seen:
                continue
            seen.add(current)
            if current in steps:
                found.add(current)
            else:
                queue.extend(self._successors(current))
        return found

    def _flow_order(self) -> list[str]:
        """I nodi dall'inizio alla fine: ordine topologico, con i ritorni ignorati."""
        seen: set[str] = set()
        finished: list[str] = []
        roots = [node.id for node in self.model.flowNodes if not self.into[node.id] and not node.attachedToRef]
        for root in reversed([*roots, *self.nodes]):
            if root in seen:
                continue
            seen.add(root)
            stack = [(root, iter(reversed(self._successors(root))))]
            while stack:
                current, successors = stack[-1]
                following = next((item for item in successors if item not in seen), None)
                if following is None:
                    finished.append(current)
                    stack.pop()
                else:
                    seen.add(following)
                    stack.append((following, iter(reversed(self._successors(following)))))
        return finished[::-1]

    def _place_nodes(self, step_scope: dict[str, str]) -> None:
        """Ogni elemento nella sua fase; inizio, fini e cio' che non sta sul flusso nella vista d'insieme."""
        for step_id, node_id in self._step_nodes().items():
            self.scope[node_id] = step_scope[step_id]
        for node in self.model.flowNodes:
            if node.type in {"startEvent", "endEvent"} or node.triggeredByEvent or node.instantiate:
                self.scope[node.id] = ""
        compensated = {
            association.targetRef: association.sourceRef for association in self.model.associations
            if association.targetRef in self.nodes and self.nodes[association.targetRef].isForCompensation
        }
        waiting = [node for node in self.model.flowNodes if node.id not in self.scope]
        while waiting:
            placed = False
            for certain in (True, False):
                for node in waiting:
                    scope = self._scope_of(node, compensated, certain=certain)
                    if scope is not None:
                        self.scope[node.id] = scope
                        placed = True
                        if not certain:
                            break
                if placed:
                    break
            waiting = [node for node in waiting if node.id not in self.scope]
            if not placed:
                for node in waiting:
                    self.scope[node.id] = ""
                return

    def _scope_of(self, node: BPMNFlowNode, compensated: dict[str, str], *, certain: bool) -> str | None:
        host = node.attachedToRef or compensated.get(node.id)
        if host:
            return self.scope.get(host)
        before = [self.scope.get(flow.sourceRef) for flow in self.into[node.id]]
        after = [self.scope.get(flow.targetRef) for flow in self.out[node.id]]
        inside_before = {scope for scope in before if scope}
        if len(before) > 1 and node.type.endswith("Gateway"):
            # Un punto di incontro sta con cio' che lo precede quando arriva tutto
            # da una fase, altrimenti apre la fase che riceve.
            if None not in before and len(inside_before) == 1 and "" not in before:
                return next(iter(inside_before))
            following = next((scope for scope in after if scope), None)
            if following is not None and (None not in before or not certain):
                return following
            # Piu' fasi che arrivano alla fine si incontrano nella vista d'insieme: dentro una di loro sembrerebbe un giro.
            if self.joins_in_overview and len(inside_before) > 1 and all(scope == "" for scope in after):
                return ""
        elif inside_before:
            return before[0] or next(iter(inside_before))
        if certain:
            return next((scope for scope in after if scope), None) if before and None not in before else None
        return next((scope for scope in [*before, *after] if scope), None)

    def _keep_together_what_runs_together(self) -> None:
        """Il lavoro che procede in parallelo sta in una fase sola.

        Un sottoprocesso finisce quando finiscono tutti i suoi percorsi: un ramo
        parallelo che ne uscisse da solo cambierebbe cosa aspetta cosa.
        """
        ends = {node.id for node in self.model.flowNodes if node.type == "endEvent"}
        for _ in range(len(self.label) + 1):
            changed = False
            for split in self.model.flowNodes:
                together = self._running_together(split)
                home = self.scope.get(split.id)
                self.side_ends |= together & ends
                if not together or not home:
                    continue
                for node_id in together - ends:
                    if self.scope.get(node_id) != home and not self._detached(self.nodes[node_id]):
                        self.scope[node_id] = home
                        changed = True
            if not changed:
                return

    def _running_together(self, split: BPMNFlowNode) -> set[str]:
        """I nodi che corrono insieme dopo questo punto, fino a dove i rami si aspettano."""
        if split.type == "boundaryEvent" and not split.cancelActivity and split.attachedToRef:
            branches = [
                self._reach(flow.targetRef) for flow in [*self.out[split.id], *self.out[split.attachedToRef]]
            ]
            if len(branches) < 2:
                return set()
            return branches[0] - set().union(*branches[1:])
        if split.type not in _SPLITS_THAT_RUN_TOGETHER or len(self.out[split.id]) < 2:
            return set()
        branches = [self._reach(flow.targetRef) for flow in self.out[split.id]]
        shared = set.intersection(*branches)
        if shared:
            # I rami si aspettano nel primo punto che nessuno puo' evitare.
            join = next((node_id for node_id in self._flow_order_cached() if node_id in shared
                         and all(node_id in branch for branch in branches)
                         and self._unavoidable(node_id, split.id)), None)
            if join is not None:
                inside = set().union(*(self._reach(flow.targetRef, stop=join) for flow in self.out[split.id]))
                return inside | ({join} if self.nodes[join].type.endswith("Gateway") else set())
        # Un ramo che non torna (un avviso, una copia per conoscenza): il
        # percorso che continua e' quello che arriva piu' lontano.
        main = max(range(len(branches)), key=lambda index: (len(branches[index]), -index))
        aside = set().union(*(branch for index, branch in enumerate(branches) if index != main))
        return aside - branches[main]

    def _flow_order_cached(self) -> list[str]:
        if not hasattr(self, "_order"):
            self._order = self._flow_order()
        return self._order

    def _unavoidable(self, node_id: str, split_id: str) -> bool:
        ends = {node.id for node in self.model.flowNodes if node.type == "endEvent"}
        return all(
            not (self._reach(flow.targetRef, stop=node_id) & ends) for flow in self.out[split_id]
        )

    def _reach(self, node_id: str, stop: str | None = None) -> set[str]:
        seen: set[str] = set()
        queue = deque([node_id])
        while queue:
            current = queue.popleft()
            if current == stop or current in seen:
                continue
            seen.add(current)
            queue.extend(self._successors(current))
        return seen

    def _dissolve_thin_phases(self) -> None:
        """Una fase rimasta con un passaggio solo non e' una fase: il passaggio torna nella vista d'insieme.

        Di una fase rimasta senza passaggi le decisioni seguono la fase da cui arrivano.
        """
        steps = Counter(
            self.scope[node.id] for node in self.model.flowNodes
            if not (node.type.endswith("Event") or node.type.endswith("Gateway"))
        )
        for node_id in self._flow_order_cached():
            scope = self.scope[node_id]
            if not scope or steps[scope]:
                continue
            before = {self.scope[flow.sourceRef] for flow in self.into[node_id]} - {scope}
            self.scope[node_id] = next(iter(before)) if len(before) == 1 else ""
        for node_id, scope in self.scope.items():
            if scope and steps[scope] < 2:
                self.scope[node_id] = ""

    # --- il disegno a due livelli --------------------------------------------

    def _build(self, order: list[str]) -> None:
        model = self.model
        self.box = {
            phase: BPMNFlowNode(
                id=xml_id(phase, "Phase", self.used_ids), type="subProcess", name=self.label[phase],
                documentation=json_documentation("phase", {"label": self.label[phase], "roles": self._roles(phase)}),
            )
            for phase in order
        }
        self.new_nodes: list[BPMNFlowNode] = []
        self.new_flows: list[BPMNSequenceFlow] = []
        for node in model.flowNodes:
            if self.scope[node.id]:
                node.parentId = self.box[self.scope[node.id]].id
        inner = [
            flow for flow in model.sequenceFlows if self.scope[flow.sourceRef] == self.scope[flow.targetRef]
        ]
        crossing = [flow for flow in model.sequenceFlows if flow not in inner]
        self._gather_closing_ends(crossing)
        entries: dict[str, dict[str, list[tuple[str, str]]]] = defaultdict(lambda: defaultdict(list))
        for flow in crossing:
            if not self.scope[flow.sourceRef]:
                target = self.scope[flow.targetRef]
                entries[target][flow.targetRef].append((flow.id, flow.name or ""))
                flow.targetRef = self.box[target].id
                self.new_flows.append(flow)
        for phase in order:
            self._leave(phase, [flow for flow in crossing if self.scope.get(flow.sourceRef) == phase], entries)
        for phase in order:
            self._enter(phase, entries[phase])

        model.flowNodes = [
            *(node for node in model.flowNodes if not node.parentId),
            *self.box.values(),
            *self.new_nodes,
            *(node for node in model.flowNodes if node.parentId),
        ]
        model.sequenceFlows = [*inner, *self.new_flows]
        self._merge_before_shared_targets()
        self._drop_idle_merges()
        self._gather_passages(order)
        self._rebuild_lanes(order)
        self._move_documents()
        self._lift_message_flows()

    def _roles(self, phase: str) -> list[str]:
        names = {lane.id: lane.name for lane in self.model.lanes}
        return list(dict.fromkeys(
            names[node.laneId] for node in self.model.flowNodes
            if self.scope[node.id] == phase and node.laneId in names
        ))

    def _node(self, seed: str, kind: str, name: str, phase: str | None) -> BPMNFlowNode:
        prefix = {"startEvent": "Start", "endEvent": "End"}.get(kind, "Gateway")
        node = BPMNFlowNode(
            id=xml_id(f"{prefix}_{seed}", prefix, self.used_ids), type=kind, name=name,  # type: ignore[arg-type]
            parentId=self.box[phase].id if phase else None,
        )
        self.new_nodes.append(node)
        return node

    def _flow(self, source: str, target: str, name: str = "", condition: str | None = None) -> BPMNSequenceFlow:
        flow = BPMNSequenceFlow(
            id=xml_id(f"Flow_{source}_{target}", "Flow", self.used_ids),
            sourceRef=source, targetRef=target, name=name or None, conditionExpression=condition,
        )
        self.new_flows.append(flow)
        return flow

    def _gather_closing_ends(self, crossing: list[BPMNSequenceFlow]) -> None:
        """Le fini che appartengono a una fase sola stanno nella fase, quando sono piu' d'una.

        Nella vista d'insieme restano una sola fine per fase: "respinta",
        "annullata" e "scaduta" sono dettagli di quella fase.
        """
        self.closing: dict[str, str] = {}
        self.ends_inside: set[str] = set()
        by_phase: dict[str, list[BPMNFlowNode]] = defaultdict(list)
        for node in self.model.flowNodes:
            if node.type != "endEvent":
                continue
            sources = {self.scope[flow.sourceRef] for flow in self.into[node.id]}
            if len(sources) == 1 and "" not in sources and node.eventDefinition is None:
                by_phase[next(iter(sources))].append(node)
        for phase, ends in by_phase.items():
            loud = [node for node in ends if node.id not in self.side_ends]
            inside = [node for node in ends if node.id in self.side_ends] + (loud if len(loud) > 1 else [])
            for node in inside:
                node.parentId = self.box[phase].id
                self.ends_inside.add(node.id)
            if len(loud) > 1:
                shared = self._node(f"{phase}_closed", "endEvent", self.words["closed"], None)
                self.scope[shared.id] = ""
                self.nodes[shared.id] = shared
                self.closing.update({node.id: shared.id for node in loud})

    def _leave(
        self, phase: str, flows: list[BPMNSequenceFlow], entries: dict[str, dict[str, list[tuple[str, str]]]]
    ) -> None:
        """Le uscite di una fase: una fine dentro per ogni modo di uscire, e fuori dove portano."""
        exits: dict[tuple[str, str], _Exit] = {}
        for flow in flows:
            if flow.targetRef in self.ends_inside:
                self.new_flows.append(flow)
                if flow.targetRef not in self.closing:
                    continue
                key = ("", self.closing[flow.targetRef])
            else:
                key = (self.scope[flow.targetRef], flow.targetRef)
            exits.setdefault(key, _Exit(*key)).flows.append(flow)
        if not exits:
            return
        self._name_exits(list(exits.values()))
        box = self.box[phase]
        outlet = box.id
        if len(exits) > 1:
            choice = self._node(f"{phase}_outcome", "exclusiveGateway", self.words["how"].format(phase=box.name), None)
            self._flow(box.id, choice.id)
            outlet = choice.id
        for way in exits.values():
            name = way.name if len(exits) > 1 else ""
            target = self.box[way.target_scope].id if way.target_scope else way.target
            onward = self._flow(outlet, target, name, name or None)
            outward = [flow for flow in way.flows if flow.targetRef not in self.ends_inside]
            if outward:
                ending = self._node(f"{phase}_{way.target}", "endEvent", way.name, phase)
                ending.continues = [onward.id]
                for flow in outward:
                    flow.targetRef = ending.id
                    self.new_flows.append(flow)
            for flow in way.flows:
                if flow.targetRef in self.ends_inside:
                    self.nodes[flow.targetRef].continues = [onward.id]
            if way.target_scope:
                spoken = name if name and way.decided else self.words["comes_from"].format(phase=box.name)
                entries[way.target_scope][way.target].append((onward.id, spoken))

    def _name_exits(self, exits: list[_Exit]) -> None:
        """Il nome di ogni uscita: l'esito che la decide, o dove porta il lavoro."""
        gateways = {node.id for node in self.nodes.values() if node.type.endswith("Gateway")}
        for way in exits:
            outcomes = list(dict.fromkeys(
                (flow.name or "").strip() for flow in way.flows
                if flow.sourceRef in gateways and (flow.name or "").strip()
            ))
            target = self.nodes[way.target]
            if not way.target_scope and target.type == "endEvent":
                way.name = target.name
            elif len(exits) == 1:
                way.name = self.words["done"]
            elif len(outcomes) == 1 and len(outcomes[0]) > 3:
                way.name, way.decided = outcomes[0], True
            elif way.target_scope:
                way.name = self.words["goes_to"].format(phase=self.label[way.target_scope])
            else:
                way.name = target.name
        repeated = Counter(way.name for way in exits)
        for way in exits:
            if repeated[way.name] > 1 and self.nodes[way.target].name:
                way.name = f"{way.name}: {self.nodes[way.target].name}"

    def _enter(self, phase: str, entries: dict[str, list[tuple[str, str]]]) -> None:
        """L'inizio di una fase, con la scelta del punto quando il lavoro vi rientra in punti diversi."""
        if not entries:
            return
        start = self._node(f"{phase}", "startEvent", self.words["begin"], phase)
        if len(entries) == 1:
            target, arrivals = next(iter(entries.items()))
            self._flow(start.id, target).continues = [flow_id for flow_id, _ in arrivals]
            return
        choice = self._node(f"{phase}_entry", "exclusiveGateway", self.words["where"], phase)
        self._flow(start.id, choice.id)
        for target, arrivals in entries.items():
            spoken = list(dict.fromkeys(name for _, name in arrivals if name))
            name = " / ".join(spoken[:2]) or self.words["first_time"]
            self._flow(choice.id, target, name, name).continues = [flow_id for flow_id, _ in arrivals]

    def _merge_before_shared_targets(self) -> None:
        """Piu' collegamenti verso lo stesso elemento si incontrano prima in un gateway esclusivo."""
        by_id = {node.id: node for node in self.model.flowNodes}
        incoming: dict[str, list[BPMNSequenceFlow]] = defaultdict(list)
        for flow in self.model.sequenceFlows:
            incoming[flow.targetRef].append(flow)
        added_from = len(self.new_flows)
        first_node = len(self.new_nodes)
        for target, flows in incoming.items():
            node = by_id[target]
            if len(flows) < 2 or node.type.endswith("Gateway") and len(
                [flow for flow in self.model.sequenceFlows if flow.sourceRef == target]
            ) < 2:
                continue
            merge = self._node(f"{target}_merge", "exclusiveGateway", "", None)
            merge.parentId = node.parentId
            merge.laneId = node.laneId
            for flow in flows:
                flow.targetRef = merge.id
            self._flow(merge.id, target)
        self.model.flowNodes.extend(self.new_nodes[first_node:])
        self.model.sequenceFlows.extend(self.new_flows[added_from:])

    def _drop_idle_merges(self) -> None:
        """Un punto di incontro rimasto con un'entrata e un'uscita non dice piu' niente."""
        for node in list(self.model.flowNodes):
            if not node.type.endswith("Gateway") or node.sourceRefs or node.defaultFlowId:
                continue
            into = [flow for flow in self.model.sequenceFlows if flow.targetRef == node.id]
            out = [flow for flow in self.model.sequenceFlows if flow.sourceRef == node.id]
            if len(into) == 1 and len(out) == 1:
                into[0].targetRef = out[0].targetRef
                self.model.sequenceFlows.remove(out[0])
                self.model.flowNodes.remove(node)

    def _gather_passages(self, order: list[str]) -> None:
        """Fra due fasi un collegamento solo, e i salti fuori dall'ordine per una strada comune quando sono troppi.

        Dieci interviste danno trenta salti fra nove fasi: disegnati uno per uno la
        vista d'insieme e' un groviglio. Da dove parte e dove arriva ogni salto resta
        scritto nelle fasi ("Prosegue in ..."), e ogni collegamento riunito dice quali
        sostituisce (`continues`): chi esegue il processo li ritrova uno per uno.
        """
        into = {flow.targetRef: flow for flow in self.model.sequenceFlows}
        out = {flow.sourceRef: flow for flow in self.model.sequenceFlows}
        leaves = {self.box[phase].id: phase for phase in order}
        arrives = dict(leaves)
        # Solo i raccordi nati qui: una decisione del processo rimasta fra due fasi non si riunisce e non si toglie.
        gateways = {
            node.id for node in self.model.flowNodes
            if node.type == "exclusiveGateway" and not node.parentId and node.id not in self.nodes
        }
        for phase in order:
            box = self.box[phase].id
            if box in out and out[box].targetRef in gateways and out[box].targetRef not in arrives:
                after = [flow for flow in self.model.sequenceFlows if flow.targetRef == out[box].targetRef]
                if len(after) == 1:
                    leaves[out[box].targetRef] = phase
            if box in into and into[box].sourceRef in gateways and into[box].sourceRef not in leaves:
                before = [flow for flow in self.model.sequenceFlows if flow.sourceRef == into[box].sourceRef]
                if len(before) == 1:
                    arrives[into[box].sourceRef] = phase
        passages: dict[tuple[str, str], list[BPMNSequenceFlow]] = defaultdict(list)
        for flow in self.model.sequenceFlows:
            if flow.sourceRef in leaves and flow.targetRef in arrives:
                passages[(leaves[flow.sourceRef], arrives[flow.targetRef])].append(flow)
        following = dict(pairwise(order))
        jumps = {pair: flows for pair, flows in passages.items() if following.get(pair[0]) != pair[1]}

        gathered: list[BPMNSequenceFlow] = []
        first_new = len(self.new_flows)
        if len(jumps) > len(order):
            junction = self._node("phases", "exclusiveGateway", self.words["which"], None)
            self.model.flowNodes.append(junction)
            for side, end in ((0, "sourceRef"), (1, "targetRef")):
                for phase in order:
                    flows = [flow for pair, group in jumps.items() if pair[side] == phase for flow in group]
                    if not flows:
                        continue
                    outside = getattr(flows[0], end)
                    name = self.label[phase] if side else self.words["elsewhere"]
                    source, target = (junction.id, outside) if side else (outside, junction.id)
                    self._flow(source, target, name, name).continues = [flow.id for flow in flows]
            gathered += [flow for flows in jumps.values() for flow in flows]
            passages = {pair: flows for pair, flows in passages.items() if pair not in jumps}  # type: ignore[assignment]
        for (_, target), flows in passages.items():
            if len(flows) > 1:
                name = self.words["goes_to"].format(phase=self.label[target])
                self._flow(flows[0].sourceRef, flows[0].targetRef, name, name).continues = [flow.id for flow in flows]
                gathered += flows
        replaced = {flow.id for flow in gathered}
        self.model.sequenceFlows = [
            *(flow for flow in self.model.sequenceFlows if flow.id not in replaced), *self.new_flows[first_new:]
        ]
        self._drop_spare_gateways([node_id for node_id in [*leaves, *arrives] if node_id in gateways])

    def _drop_spare_gateways(self, candidates: list[str]) -> None:
        """Un gateway accanto a una fase con un'entrata e un'uscita non sceglie piu' niente."""
        boxes = {box.id for box in self.box.values()}
        for node_id in candidates:
            into = [flow for flow in self.model.sequenceFlows if flow.targetRef == node_id]
            out = [flow for flow in self.model.sequenceFlows if flow.sourceRef == node_id]
            if len(into) != 1 or len(out) != 1:
                continue
            # Resta il collegamento che riunisce gli altri; se nessuno riunisce, quello lontano dalla fase.
            if into[0].sourceRef in boxes and not into[0].continues:
                out[0].sourceRef = into[0].sourceRef
                out[0].name = out[0].conditionExpression = None
                self.model.sequenceFlows.remove(into[0])
            else:
                into[0].targetRef = out[0].targetRef
                self.model.sequenceFlows.remove(out[0])
            self.model.flowNodes = [node for node in self.model.flowNodes if node.id != node_id]

    def _rebuild_lanes(self, order: list[str]) -> None:
        """In ogni fase le corsie dei soli ruoli che ci lavorano; nessuna nella vista d'insieme.

        Una fase la svolgono piu' ruoli: metterla nella corsia di uno solo
        direbbe che e' sua.
        """
        flat = self.model.lanes
        lanes: list[BPMNLane] = []
        for phase in order:
            box = self.box[phase]
            members = [node for node in self.model.flowNodes if node.parentId == box.id]
            here: dict[str, BPMNLane] = {}
            for lane in flat:
                refs = [node for node in members if node.laneId == lane.id]
                if not refs:
                    continue
                copy = BPMNLane(
                    id=xml_id(f"{lane.id}_{phase}", "Lane", self.used_ids), name=lane.name,
                    parentId=box.id, sourceRefs=list(lane.sourceRefs),
                )
                here[lane.id] = copy
                for node in refs:
                    node.laneId = copy.id
                lanes.append(copy)
            known = {lane.id for lane in here.values()}
            self._spread_lanes(members, known)
            for lane in here.values():
                lane.flowNodeRefs = [node.id for node in members if node.laneId == lane.id]
        for node in self.model.flowNodes:
            if not node.parentId:
                node.laneId = None
        self.model.lanes = lanes

    def _spread_lanes(self, members: list[BPMNFlowNode], known: set[str]) -> None:
        """Eventi e gateway aggiunti ai bordi della fase stanno accanto al passaggio che collegano."""
        by_id = {node.id: node for node in members}
        near: dict[str, list[str]] = defaultdict(list)
        for flow in self.model.sequenceFlows:
            if flow.sourceRef in by_id and flow.targetRef in by_id:
                near[flow.targetRef].append(flow.sourceRef)
        for flow in self.model.sequenceFlows:
            if flow.sourceRef in by_id and flow.targetRef in by_id:
                near[flow.sourceRef].append(flow.targetRef)
        changed = True
        while changed:
            changed = False
            for node in members:
                if node.laneId in known or not node.type.endswith(("Event", "Gateway")):
                    continue
                lane = next((by_id[item].laneId for item in near[node.id] if by_id[item].laneId in known), None)
                if lane:
                    node.laneId, changed = lane, True
        for node in members:
            if node.laneId not in known:
                node.laneId = None

    def _move_documents(self) -> None:
        """Ogni documento accanto ai passaggi che lo usano, ripetuto nelle fasi che se lo passano."""
        parent = {node.id: node.parentId for node in self.model.flowNodes}
        for name in ("dataObjects", "dataStores"):
            placed = []
            for item in getattr(self.model, name):
                views: dict[str | None, list] = defaultdict(list)
                for association in self.model.associations:
                    if item.id == association.sourceRef and association.targetRef in parent:
                        views[parent[association.targetRef]].append(association)
                    elif item.id == association.targetRef and association.sourceRef in parent:
                        views[parent[association.sourceRef]].append(association)
                for index, (view, associations) in enumerate(views.items()):
                    if index == 0:
                        item.parentId = view
                        placed.append(item)
                        continue
                    copy = item.model_copy(update={
                        "id": xml_id(f"{item.id}_{index + 1}", "DataObject", self.used_ids),
                        "parentId": view, "sourceRefs": [], "sourceNodeRef": None,
                    })
                    for association in associations:
                        if association.sourceRef == item.id:
                            association.sourceRef = copy.id
                        else:
                            association.targetRef = copy.id
                    placed.append(copy)
                if not views:
                    placed.append(item)
            setattr(self.model, name, placed)

    def _lift_message_flows(self) -> None:
        """Nella vista d'insieme lo scambio con l'esterno e' della fase, uno per direzione."""
        parent = {node.id: node.parentId for node in self.model.flowNodes if node.parentId}
        merged: dict[tuple[str, str], list[BPMNMessageFlow]] = defaultdict(list)
        for flow in self.model.messageFlows:
            merged[(parent.get(flow.sourceRef, flow.sourceRef), parent.get(flow.targetRef, flow.targetRef))].append(flow)
        lifted = []
        for (source, target), flows in merged.items():
            names = list(dict.fromkeys(flow.name for flow in flows if flow.name))
            name = ", ".join(names[:2])
            if len(names) > 2:
                name = self.words["and_more"].format(names=name, count=len(names) - 2)
            lifted.append(flows[0].model_copy(update={
                "sourceRef": source, "targetRef": target, "name": name or None,
                "documentation": flows[0].documentation if len(flows) == 1 else json_documentation(
                    "message_flow", {"exchanges": [
                        {"label": flow.name, "from": self._name(flow.sourceRef), "to": self._name(flow.targetRef)}
                        for flow in flows
                    ]}
                ),
                "sourceRefs": list(dict.fromkeys(ref for flow in flows for ref in flow.sourceRefs)),
            }))
        self.model.messageFlows = lifted

    def _name(self, ref: str) -> str:
        if ref in self.nodes:
            return self.nodes[ref].name
        return next((item.name for item in self.model.participants if item.id == ref), ref)


def _cheapest_cuts(crossing: list[int], count: int) -> list[int]:
    """`count - 1` tagli con meno collegamenti attraversati, in parti di dimensione simile."""
    size = len(crossing) - 1
    average = size / count
    low, high = max(2, int(average * 0.5)), max(3, int(average * 1.6) + 1)
    best: list[dict[int, tuple[float, int]]] = [{0: (0.0, -1)}]
    for _ in range(count):
        row: dict[int, tuple[float, int]] = {}
        for start, (cost, _previous) in best[-1].items():
            for end in range(start + low, min(size, start + high) + 1):
                here = cost + (crossing[end] if end < size else 0) + abs(end - start - average) / (size + 1)
                if end not in row or here < row[end][0]:
                    row[end] = (here, start)
        best.append(row)
    if size not in best[-1]:
        return [round(size * index / count) for index in range(1, count)]
    cuts: list[int] = []
    end = size
    for row in reversed(best[1:]):
        end = row[end][1]
        if end > 0:
            cuts.append(end)
    return cuts[::-1]


def views_of(nodes: Iterable[BPMNFlowNode]) -> dict[str | None, list[BPMNFlowNode]]:
    """I nodi di ogni vista: il processo (`None`) e ciascun sottoprocesso."""
    views: dict[str | None, list[BPMNFlowNode]] = defaultdict(list)
    for node in nodes:
        views[node.parentId].append(node)
    return dict(views)
