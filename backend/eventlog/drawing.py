"""Dai blocchi scoperti in un log (``discovery``) al disegno BPMN che si apre nel canvas."""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.models import BPMNFlowNode, BPMNSemanticModel, BPMNSequenceFlow
from backend.eventlog.discovery import Block


@dataclass(frozen=True, slots=True)
class Drawing:
    xml: str
    #: Passo del log -> elemento del disegno: l'abbinamento non va indovinato dopo.
    elements: dict[str, str]


def draw(block: Block, *, name: str) -> Drawing:
    """Il BPMN dei blocchi, impaginato. Le strade di una scelta portano la loro quota di passaggi."""
    pen = _Pen()
    start, end = pen.node("startEvent", "Inizio"), pen.node("endEvent", "Fine")
    last = pen.block(block, _Loose(start))
    pen.connect(last, end)
    model = BPMNSemanticModel(id="Process_1", name=name, flowNodes=pen.nodes, sequenceFlows=pen.flows)
    return Drawing(apply_enterprise_layout(model, process_name=name), pen.elements)


@dataclass(frozen=True, slots=True)
class _Loose:
    """Una freccia che esce da un nodo e non ha ancora dove arrivare."""

    source: str
    label: str | None = None


@dataclass(slots=True)
class _Pen:
    nodes: list[BPMNFlowNode] = field(default_factory=list)
    flows: list[BPMNSequenceFlow] = field(default_factory=list)
    elements: dict[str, str] = field(default_factory=dict)

    def node(self, kind: str, name: str) -> str:
        prefix = {"task": "Task", "exclusiveGateway": "Scelta", "parallelGateway": "Parallelo"}.get(kind, "Event")
        made = BPMNFlowNode.model_validate({"id": f"{prefix}_{len(self.nodes) + 1}", "type": kind, "name": name})
        self.nodes.append(made)
        return made.id

    def connect(self, loose: _Loose, target: str) -> None:
        self.flows.append(BPMNSequenceFlow(
            id=f"Flow_{len(self.flows) + 1}", sourceRef=loose.source, targetRef=target, name=loose.label,
            visibleName=loose.label is not None,
        ))

    def block(self, block: Block, loose: _Loose) -> _Loose:
        """Disegna il blocco a partire dalla freccia ``loose`` e restituisce quella che ne esce."""
        if block.kind == "nothing":
            return loose
        if block.kind == "step":
            step = self.elements[block.name] = self.node("task", block.name)
            self.connect(loose, step)
            return _Loose(step)
        if block.kind == "sequence":
            for child in block.children:
                loose = self.block(child, loose)
            return loose
        if block.kind == "loop":
            return self._loop(block, loose)
        gateway = "exclusiveGateway" if block.kind == "choice" else "parallelGateway"
        split, join = self.node(gateway, ""), self.node(gateway, "")
        self.connect(loose, split)
        passed = sum(child.times for child in block.children)
        for child in block.children:
            label = _share(child.times, passed) if block.kind == "choice" else None
            self.connect(self.block(child, _Loose(split, label)), join)
        return _Loose(join)

    def _loop(self, block: Block, loose: _Loose) -> _Loose:
        body, redo = block.children
        back, decide = self.node("exclusiveGateway", ""), self.node("exclusiveGateway", "")
        self.connect(loose, back)
        self.connect(self.block(body, _Loose(back)), decide)
        passed = block.times + redo.times
        self.connect(self.block(redo, _Loose(decide, _share(redo.times, passed))), back)
        return _Loose(decide, _share(block.times, passed))


def _share(times: int, total: int) -> str:
    share = 100 * times / total if total else 0.0
    if 0 < share < 1:
        return "<1%"
    if 99 < share < 100:
        return ">99%"
    return f"{share:.0f}%"
