"""Un processo diviso in piu' processi: per ognuno, il piano della sua parte.

Il taglio si fa sul grafo compilato e non sul testo del piano: li' ogni
passaggio, decisione ed eccezione ha gia' il suo posto nel flusso, e cio' che
attraversa un confine si vede. Un collegamento che esce diventa una fine («Prosegue
in ...») nel processo che lo lascia e un arrivo («Arriva da ...») in quello che lo
riceve, con le stesse parole che DeliR usa gia' fra una fase e l'altra.

Ogni parte torna un piano che descrive il suo grafo intero (`graph_mode.py`): si
ricompila uguale, e si puo' rivedere, simulare e correggere come ogni altro.
Un passaggio che le fonti raccontano ma che il disegno di partenza non colloca non
sparisce: resta nel piano della parte come domanda aperta.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from backend.bpmn.compiler import build_bpmn_semantic_model
from backend.bpmn.models import BPMNFlowNode, BPMNSemanticModel, BPMNSequenceFlow
from backend.bpmn.phases import WORDS, PhaseFold
from backend.bpmn.plan_import import EXCEPTION_KINDS, GATEWAY_TYPES, STEP_TYPES
from backend.process_understanding import (
    BpmnParticipantTopology,
    ProcessBoundaries,
    ProcessDecision,
    ProcessDecisionOutcome,
    ProcessEvent,
    ProcessExceptionPath,
    ProcessFlowEdge,
    ProcessPhase,
    ProcessStep,
    ProcessStructure,
    ProcessUnderstanding,
    ProcessUnknown,
)

_EVENT_TYPES = {"startEvent": "start", "endEvent": "end"}


def _ending_id(part: str) -> str:
    return f"continues_{part}"


class EmptyPart(ValueError):
    """Una parte in cui il disegno non mette nessun passaggio: non puo' essere un processo."""


@dataclass
class ProcessParts:
    """I piani delle parti, nell'ordine chiesto, e chi passa il lavoro a chi."""

    plans: dict[str, ProcessUnderstanding]
    handoffs: list[tuple[str, str]] = field(default_factory=list)

    def ending(self, source: str, target: str) -> str:
        """Il nome della fine con cui ``source`` passa il lavoro a ``target``."""
        return next(event.label for event in self.plans[source].events if event.id == _ending_id(target))


def cut_into_parts(plan: ProcessUnderstanding, parts: list[ProcessPhase], detail: str = "phases") -> ProcessParts:
    """Divide il piano nelle parti chieste. Stesso piano e stesse parti, stesso risultato.

    Args:
        plan: Il piano del processo intero. Non viene modificato.
        parts: Le parti, in ordine: id, nome e passaggi.
        detail: Come si leggono i disegni delle parti (`ProcessStructure.detail`).

    Raises:
        EmptyPart: una parte non ha passaggi nel disegno.
    """
    return _Cut(plan, parts, detail).run()


class _Cut:
    def __init__(self, plan: ProcessUnderstanding, parts: list[ProcessPhase], detail: str) -> None:
        self.plan = plan
        self.parts = parts
        self.detail = detail
        self.words = WORDS[plan.language]
        self.part_of_step = {step_id: part.id for part in parts for step_id in part.step_ids}
        self.name = {part.id: part.label for part in parts}
        whole = plan.model_copy(deep=True)
        roles = plan.structure.roles if plan.structure else []
        whole.structure = ProcessStructure(roles=roles, phases=parts, detail="steps")
        self.model: BPMNSemanticModel = build_bpmn_semantic_model(
            process_id="whole", process_name=plan.title, process=whole
        )
        self.whole = whole

    def run(self) -> ProcessParts:
        self._straighten_ends()
        fold = PhaseFold(self.model, self.whole, {node.id for node in self.model.flowNodes})
        self.scope = fold.scopes()
        self.nodes = {node.id: node for node in self.model.flowNodes}
        self.kept: dict[str, str] = {}
        self._name_nodes()
        self._place_what_floats()
        handoffs = sorted(
            {(self.scope[flow.sourceRef], self.scope[flow.targetRef]) for flow in self._crossing()},
            key=lambda pair: tuple(list(self.name).index(part) for part in pair),
        )
        return ProcessParts(plans={part.id: self._part(part) for part in self.parts}, handoffs=handoffs)

    # --- il grafo prima del taglio --------------------------------------------

    def _straighten_ends(self) -> None:
        """Un punto di incontro che porta solo a una fine non e' lavoro di nessuno: ogni ramo ha la sua fine."""
        ends = {node.id for node in self.model.flowNodes if node.type == "endEvent"}
        for _ in self.model.flowNodes:
            out: dict[str, list[BPMNSequenceFlow]] = defaultdict(list)
            for flow in self.model.sequenceFlows:
                out[flow.sourceRef].append(flow)
            meeting = next((
                node for node in self.model.flowNodes
                if node.type == "exclusiveGateway" and not node.sourceRefs and len(out[node.id]) == 1
                and out[node.id][0].targetRef in ends
            ), None)
            if meeting is None:
                return
            onward = out[meeting.id][0]
            self.model.flowNodes.remove(meeting)
            self.model.sequenceFlows.remove(onward)
            for flow in self.model.sequenceFlows:
                if flow.targetRef == meeting.id:
                    flow.targetRef = onward.targetRef

    def _name_nodes(self) -> None:
        """L'elemento del piano di ogni nodo; un ramo che il compilatore disegna senza dirlo si ritrova dal nome."""
        for node in self.model.flowNodes:
            for ref in node.sourceRefs:
                kind, _, item = ref.partition(":")
                if kind in {"steps", "events", "decisions"} or kind == "exceptions" and node.type == "boundaryEvent":
                    self.kept.setdefault(node.id, item)
        taken = set(self.kept.values())
        by_label: dict[str, list[ProcessStep]] = defaultdict(list)
        for step in self.plan.steps:
            if step.id not in taken:
                by_label[_plain(step.label)].append(step)
        for node in self.model.flowNodes:
            same = by_label.get(_plain(node.name))
            if node.type in STEP_TYPES and node.id not in self.kept and same:
                self.kept[node.id] = same.pop(0).id

    def _place_what_floats(self) -> None:
        """Inizio, fini e passaggi a evento stanno nella parte che li tocca; una fine comune, in ognuna che ci arriva."""
        for node in self.model.flowNodes:
            if node.triggeredByEvent:
                self.scope[node.id] = self.part_of_step.get(self.kept.get(node.id, ""), self.parts[0].id)
        for node in list(self.model.flowNodes):
            if self.scope.get(node.id):
                continue
            into = [flow for flow in self.model.sequenceFlows if flow.targetRef == node.id]
            before = list(dict.fromkeys(self.scope[flow.sourceRef] for flow in into if self.scope.get(flow.sourceRef)))
            after = [self.scope[flow.targetRef] for flow in self.model.sequenceFlows
                     if flow.sourceRef == node.id and self.scope.get(flow.targetRef)]
            # Una fine raggiunta da piu' processi e' dell'ultimo che ci arriva: gli
            # altri si concludono, ma non con il risultato di un lavoro altrui.
            if node.type == "endEvent" and len(before) > 1:
                before.sort(key=list(self.name).index, reverse=True)
            self.scope[node.id] = next(iter([*before, *after]), self.parts[0].id)
            for part in before[1:] if node.type == "endEvent" else []:
                own = BPMNFlowNode(
                    id=f"{node.id}_{part}", type="endEvent", name=self.words["finished"], laneId=node.laneId
                )
                self.model.flowNodes.append(own)
                self.nodes[own.id] = own
                self.scope[own.id] = part
                for flow in into:
                    if self.scope.get(flow.sourceRef) == part:
                        flow.targetRef = own.id

    def _crossing(self) -> list[BPMNSequenceFlow]:
        return [flow for flow in self.model.sequenceFlows if self.scope[flow.sourceRef] != self.scope[flow.targetRef]]

    # --- il piano di una parte ------------------------------------------------

    def _part(self, part: ProcessPhase) -> ProcessUnderstanding:
        self.here = [node for node in self.model.flowNodes if self.scope[node.id] == part.id]
        if not any(node.type in STEP_TYPES and not node.isForCompensation for node in self.here):
            raise EmptyPart(f"«{part.label}» non ha passaggi nel disegno: uniscilo al processo vicino.")
        self.events: list[ProcessEvent] = []
        self.decisions: dict[str, ProcessDecision] = {}
        self.edges: list[ProcessFlowEdge] = []
        evidence = {edge.id: edge.source_evidence for edge in self.plan.flow_edges}
        inside = {node.id for node in self.here}
        for flow in self.model.sequenceFlows:
            if flow.sourceRef in inside and flow.targetRef in inside:
                said = [quote for ref in flow.sourceRefs if ref.startswith("flow_edges:")
                        for quote in evidence.get(ref.partition(":")[2], [])]
                self._edge(self._id(flow.sourceRef), self._id(flow.targetRef), flow.name, flow.conditionExpression, said)
        steps = self._steps()
        exceptions = self._exceptions()
        self._events_and_decisions()
        self._leave(part.id)
        self._enter(part.id)
        self._close_open_ends([step for step in steps if not step.compensates_step_id])
        self._meet_before_shared_targets()
        self._outcomes()
        return self._assemble(part, steps, exceptions)

    def _id(self, node_id: str) -> str:
        return self.kept.get(node_id, node_id)

    def _edge(
        self, source: str, target: str, label: str | None = None, condition: str | None = None,
        evidence: list[str] | None = None,
    ) -> None:
        self.edges.append(ProcessFlowEdge(
            id=f"flow_{len(self.edges) + 1}", source_id=source, target_id=target, label=label or "",
            condition=condition, source_evidence=evidence or [],
        ))

    def _performers(self, node: BPMNFlowNode) -> list[str]:
        """Chi svolge un passaggio che il piano non elenca: chi il disegno scrive sul nodo, o un attore della sua corsia."""
        named = [actor.id for actor in self.plan.actors if actor.label == node.owner]
        if named:
            return named[:1]
        lane = next((lane for lane in self.model.lanes if lane.id == node.laneId), None)
        refs = {ref.partition(":")[2] for ref in lane.sourceRefs} if lane else set()
        roles = self.plan.structure.roles if self.plan.structure else []
        for role in roles:
            if role.id in refs:
                return [actor.id for actor in self.plan.actors if actor.id in role.actor_ids][:1]
        return [actor.id for actor in self.plan.actors if actor.id in refs or lane and actor.label == lane.name][:1]

    def _steps(self) -> list[ProcessStep]:
        declared = {step.id: step for step in self.plan.steps}
        return [
            declared.get(self._id(node.id)) or ProcessStep(
                id=node.id, label=node.name or node.id, type=STEP_TYPES[node.type],  # type: ignore[arg-type]
                actor_ids=self._performers(node),
            )
            for node in self.here if node.type in STEP_TYPES
        ]

    def _exceptions(self) -> list[ProcessExceptionPath]:
        declared = {item.id: item for item in self.plan.exceptions}
        found: list[ProcessExceptionPath] = []
        for node in self.here:
            # Una compensazione torna da sola dal passaggio che compensa.
            if node.type != "boundaryEvent" or node.eventDefinition == "compensation":
                continue
            host = self._id(node.attachedToRef or "")
            known = declared.get(self._id(node.id))
            kind = node.eventDefinition if node.eventDefinition in EXCEPTION_KINDS else "auto"
            found.append(
                known.model_copy(update={"attached_to_step_id": host}) if known else ProcessExceptionPath(
                    id=node.id, label=node.name or "", trigger=node.name, kind=kind,  # type: ignore[arg-type]
                    attached_to_step_id=host, interrupting=node.cancelActivity,
                )
            )
        return found

    def _events_and_decisions(self) -> None:
        events = {event.id: event for event in self.plan.events}
        decisions = {decision.id: decision for decision in self.plan.decisions}
        for node in self.here:
            name = self._id(node.id)
            if node.type in GATEWAY_TYPES:
                known = decisions.get(name)
                self.decisions[name] = known.model_copy() if known else ProcessDecision(
                    id=name, label=node.name or "", gateway_type=GATEWAY_TYPES[node.type],  # type: ignore[arg-type]
                    actor_ids=self._performers(node),
                )
            elif node.type.endswith("Event") and node.type != "boundaryEvent":
                known_event = events.get(name)
                self.events.append(known_event or ProcessEvent(
                    id=name, label=node.name or "", type=_EVENT_TYPES.get(node.type, "intermediate"),  # type: ignore[arg-type]
                    direction="throw" if node.type in {"endEvent", "intermediateThrowEvent"} else "catch",
                    definition=node.eventDefinition or "none", condition=node.eventConditionExpression,
                ))

    def _leave(self, part: str) -> None:
        """Una fine per ogni processo a cui il lavoro passa."""
        for flow in self._crossing():
            if self.scope[flow.sourceRef] != part:
                continue
            target = self.scope[flow.targetRef]
            ending = _ending_id(target)
            if all(event.id != ending for event in self.events):
                self.events.append(ProcessEvent(
                    id=ending, label=self.words["goes_to"].format(phase=self.name[target]),
                    type="end", direction="throw", definition="none",
                ))
            self._edge(self._id(flow.sourceRef), ending, flow.name, flow.conditionExpression)

    def _enter(self, part: str) -> None:
        """Un inizio solo. Se il lavoro arriva da piu' parti, una decisione dice da dove riprende."""
        entries: dict[str, list[str]] = defaultdict(list)
        starts = [event for event in self.events if event.type == "start"]
        begun = {event.id for event in starts}
        for edge in [edge for edge in self.edges if edge.source_id in begun]:
            entries[edge.target_id].append(self.words["first_time"])
            self.edges.remove(edge)
        for flow in self._crossing():
            if self.scope[flow.targetRef] == part:
                came = self.words["comes_from"].format(phase=self.name[self.scope[flow.sourceRef]])
                entries[self._id(flow.targetRef)].append(came)
        reached = {edge.target_id for edge in self.edges} | set(entries)
        for node in self.here:
            name = self._id(node.id)
            if name not in reached | begun and not (
                node.type == "boundaryEvent" or node.isForCompensation or node.triggeredByEvent
            ):
                entries[name].append(node.name or self.words["first_time"])
        spoken = list(dict.fromkeys(name for names in entries.values() for name in names))
        first = starts[0] if starts else ProcessEvent(
            id="part_start", label=spoken[0] if len(spoken) == 1 else self.words["begins"], type="start", definition="none",
        )
        self.events = [first, *(event for event in self.events if event.type != "start")]
        if len(entries) == 1:
            self._edge(first.id, next(iter(entries)))
            return
        self.decisions["part_entry"] = ProcessDecision(
            id="part_entry", label=self.words["where"], actor_ids=first.actor_ids
        )
        self._edge(first.id, "part_entry")
        for target, names in entries.items():
            name = " / ".join(dict.fromkeys(names))
            self._edge("part_entry", target, name, name)

    def _close_open_ends(self, steps: list[ProcessStep]) -> None:
        """Un percorso che il disegno di partenza lascia aperto si chiude qui, come farebbe da solo."""
        leaving = {edge.source_id for edge in self.edges}
        left = [name for name in [*(step.id for step in steps), *self.decisions] if name not in leaving]
        left += [event.id for event in self.events if event.type != "end" and event.id not in leaving]
        left = [name for name in left if not self._runs_by_event(name)]
        if left:
            self.events.append(ProcessEvent(
                id="part_end", label=self.words["finished"], type="end", direction="throw", definition="none",
            ))
            for name in left:
                self._edge(name, "part_end")
        arrived = {edge.target_id for edge in self.edges}
        self.events = [event for event in self.events if event.type != "end" or event.id in arrived]

    def _runs_by_event(self, step_id: str) -> bool:
        return any(self._id(node.id) == step_id and node.triggeredByEvent for node in self.here)

    def _meet_before_shared_targets(self) -> None:
        """Piu' rami verso lo stesso elemento si incontrano prima in un punto solo (OMG BPMN 2.0, 10.5.1)."""
        into: dict[str, list[ProcessFlowEdge]] = defaultdict(list)
        for edge in self.edges:
            into[edge.target_id].append(edge)
        leaving: dict[str, int] = defaultdict(int)
        for edge in self.edges:
            leaving[edge.source_id] += 1
        for target, edges in into.items():
            if len(edges) < 2 or target in self.decisions and leaving[target] < 2:
                continue
            meeting = f"{target}_meets"
            self.decisions[meeting] = ProcessDecision(id=meeting, label="", role="join")
            for edge in edges:
                edge.target_id = meeting
            self._edge(meeting, target)

    def _outcomes(self) -> None:
        """Gli esiti di ogni decisione sono i flussi che ne escono."""
        for decision in self.decisions.values():
            out = [edge for edge in self.edges if edge.source_id == decision.id]
            into = sum(1 for edge in self.edges if edge.target_id == decision.id)
            known = {_plain(outcome.label): outcome for outcome in decision.outcome_details}
            decision.role = "join" if len(out) < 2 and into > 1 else "split"
            decision.outcome_details = []
            for edge in out if len(out) > 1 else []:
                before = known.get(_plain(edge.label))
                decision.outcome_details.append(ProcessDecisionOutcome(
                    id=edge.id, label=edge.label, condition=edge.condition, target_ref=edge.target_id,
                    is_default=bool(before and before.is_default),
                    certainty=before.certainty if before else "explicit",
                    source_evidence=before.source_evidence if before else [],
                ))
            decision.outcomes = [outcome.label for outcome in decision.outcome_details if outcome.label]

    def _assemble(
        self, part: ProcessPhase, steps: list[ProcessStep], exceptions: list[ProcessExceptionPath]
    ) -> ProcessUnderstanding:
        plan = self.plan
        ids = {step.id for step in steps} | {event.id for event in self.events} | set(self.decisions)
        ids |= {exception.id for exception in exceptions}
        missing = [step for step in plan.steps if self.part_of_step.get(step.id) == part.id
                   and step.id not in set(self.kept.values())]
        phases = [
            phase.model_copy(update={"step_ids": [step_id for step_id in phase.step_ids if step_id in ids]})
            for phase in (plan.structure.phases if plan.structure else [])
            if set(phase.step_ids) & set(part.step_ids)
        ]
        phases = [phase for phase in phases if phase.step_ids]
        documents = {_plain(name) for step in steps for name in [*step.inputs, *step.outputs]}
        documents |= {_plain(name) for item in plan.input_outputs if item.step in ids for name in [*item.input, *item.output]}
        objects = [item for item in plan.data_objects if _plain(item.label) in documents or item.id in documents]
        held = {item.id for item in objects}
        topology = self._topology(ids)
        messages = topology.message_flows if topology else []
        owned: list[ProcessStep | ProcessEvent | ProcessDecision] = [*steps, *self.events, *self.decisions.values()]
        actors = {actor for item in owned for actor in item.actor_ids}
        actors |= {actor for step in missing for actor in step.actor_ids}
        actors |= {actor for item in messages for actor in (item.from_actor_id, item.to_actor_id) if actor}
        talking = {ref for item in messages for ref in (item.from_participant_id, item.to_participant_id)}
        ending = next((event for event in self.events if event.type == "end"), None)
        return ProcessUnderstanding(
            language=plan.language, title=part.label, actors=[actor for actor in plan.actors if actor.id in actors],
            events=self.events, steps=steps, sequence=[item for item in plan.sequence if item in ids],
            decisions=list(self.decisions.values()),
            handoffs=[item for item in plan.handoffs if {item.from_actor_id, item.to_actor_id} <= actors],
            data_objects=objects,
            participants=[item for item in plan.participants if item.actor_id in actors or item.id in talking],
            bpmn_topology=topology,
            document_requirements=[item for item in plan.document_requirements if item.data_object_id in held],
            input_outputs=[item for item in plan.input_outputs if item.step in ids],
            exceptions=exceptions,
            controls=[item for item in plan.controls if ids.intersection(item.subject_ids)],
            structured_business_rules=[
                item for item in plan.structured_business_rules if ids.intersection(item.applies_to_ids)
            ],
            unknowns=self._still_to_place(missing),
            boundaries=ProcessBoundaries(
                trigger=self.events[0].label, start_event=self.events[0].id, success_end=ending.label if ending else None,
            ),
            main_success_path=[item for item in plan.main_success_path if item in ids],
            flow_edges=[*self.edges, *(edge for edge in plan.flow_edges if edge.kind != "sequence" and {edge.source_id, edge.target_id} <= ids)],
            loops=[loop for loop in plan.loops if len(loop.repeated_steps) == 1 and loop.repeated_steps[0] in ids],
            relations=[item for item in plan.relations if {item.source_id, item.target_id} <= ids | {one.id for one in exceptions}],
            actor_relationships=[item for item in plan.actor_relationships if item.actor_id in actors],
            structure=ProcessStructure(
                roles=[role.model_copy(update={"actor_ids": [a for a in role.actor_ids if a in actors]})
                       for role in (plan.structure.roles if plan.structure else []) if actors.intersection(role.actor_ids)],
                phases=phases, detail=self.detail,  # type: ignore[arg-type]
            ),
        )

    def _topology(self, ids: set[str]) -> BpmnParticipantTopology | None:
        """Chi sta fuori dall'azienda e scambia messaggi con questi passaggi."""
        whole = self.plan.bpmn_topology
        if whole is None:
            return None
        messages = [
            item for item in whole.message_flows
            if (ends := {ref for ref in (item.source_ref, item.target_ref) if ref}) and ends <= ids
        ]
        talking = {ref for item in messages for ref in (item.from_participant_id, item.to_participant_id) if ref}
        people = {ref for item in messages for ref in (item.from_actor_id, item.to_actor_id) if ref}
        return BpmnParticipantTopology(
            message_flows=messages,
            pools=[
                pool for pool in whole.pools
                if not pool.is_external or {pool.id, pool.participant_id} & talking or people.intersection(pool.actor_ids)
            ],
            black_box_participant_ids=[item for item in whole.black_box_participant_ids if item in talking],
        )

    def _still_to_place(self, missing: list[ProcessStep]) -> list[ProcessUnknown]:
        if not missing:
            return []
        names = "; ".join(step.label for step in missing)
        return [ProcessUnknown(
            question=self.words["to_place"].format(steps=names), affects=self.words["to_place_affects"],
            severity="non_blocking", grounded_in=names,
        )]


def _plain(text: str | None) -> str:
    return " ".join((text or "").casefold().split())
