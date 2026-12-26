"""Dai blocchi scoperti in un log (``discovery``) al disegno BPMN che si apre nel canvas.

Il log dice il piano, il disegno lo fa il compilatore: lo stesso di ogni altro processo,
con la stessa notazione BPMN 2.0 e lo stesso controllo OMG al salvataggio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.compiler import build_bpmn_semantic_model
from backend.bpmn.models import BPMNSemanticModel
from backend.bpmn.serializer import semantic_model_to_bpmn_xml
from backend.eventlog.discovery import Block
from backend.process_understanding import (
    ProcessDecision,
    ProcessEvent,
    ProcessFlowEdge,
    ProcessStep,
    ProcessUnderstanding,
)


@dataclass(frozen=True, slots=True)
class Drawing:
    xml: str
    #: Passo del log -> elemento del disegno (il primo, se sta in piu' punti): l'abbinamento non va indovinato dopo.
    elements: dict[str, str]


def draw(block: Block, *, name: str) -> Drawing:
    """Il BPMN dei blocchi, compilato e impaginato. Le strade di una scelta portano la loro quota di passaggi."""
    model, elements = _compiled(block, name)
    return Drawing(apply_enterprise_layout(model, process_name=name), elements)


def outline(block: Block, *, name: str) -> Drawing:
    """Lo stesso BPMN senza le posizioni: per chi lo confronta con i casi e non lo mostra. Impaginarlo costa molto di piu'."""
    model, elements = _compiled(block, name)
    return Drawing(semantic_model_to_bpmn_xml(model, include_di=False), elements)


def _compiled(block: Block, name: str) -> tuple[BPMNSemanticModel, dict[str, str]]:
    plan = plan_of(block, title=name)
    model = build_bpmn_semantic_model(process_id="Process_1", process_name=name, process=plan)
    compiled = {ref: node.id for node in model.flowNodes for ref in node.sourceRefs}
    elements: dict[str, str] = {}
    for step in plan.steps:
        elements.setdefault(step.label, compiled[f"steps:{step.id}"])
    return model, elements


def plan_of(block: Block, *, title: str) -> ProcessUnderstanding:
    """I blocchi come piano completo: ogni passo, scelta e parallelo con i suoi collegamenti."""
    writer = _PlanWriter(ProcessUnderstanding(title=title))
    start = writer.event("start", "Inizio")
    last = writer.block(block, _Loose(start))
    writer.connect(last, writer.event("end", "Fine"))
    return writer.plan


@dataclass(frozen=True, slots=True)
class _Loose:
    """Una freccia che esce da un elemento e non ha ancora dove arrivare."""

    source: str
    label: str = ""


@dataclass(slots=True)
class _PlanWriter:
    plan: ProcessUnderstanding
    _written: int = field(default=0)

    def _next(self, prefix: str) -> str:
        self._written += 1
        return f"{prefix}_{self._written}"

    def event(self, kind: Literal["start", "end"], label: str) -> str:
        made = ProcessEvent(id=self._next("Evento"), label=label, type=kind, definition="none")
        self.plan.events.append(made)
        return made.id

    def step(self, label: str) -> str:
        made = ProcessStep(id=self._next("Passo"), label=label)
        self.plan.steps.append(made)
        return made.id

    def gateway(self, kind: Literal["exclusive", "parallel"], role: Literal["split", "join"]) -> str:
        made = ProcessDecision(
            id=self._next("Scelta" if kind == "exclusive" else "Parallelo"), label="", gateway_type=kind, role=role
        )
        self.plan.decisions.append(made)
        return made.id

    def connect(self, loose: _Loose, target: str) -> None:
        self.plan.flow_edges.append(ProcessFlowEdge(
            id=self._next("Freccia"), source_id=loose.source, target_id=target, label=loose.label
        ))

    def block(self, block: Block, loose: _Loose) -> _Loose:
        """Disegna il blocco a partire dalla freccia ``loose`` e restituisce quella che ne esce."""
        if block.kind == "nothing":
            return loose
        if block.kind == "step":
            step = self.step(block.name)
            self.connect(loose, step)
            return _Loose(step)
        if block.kind == "sequence":
            for child in block.children:
                loose = self.block(child, loose)
            return loose
        if block.kind == "loop":
            return self._loop(block, loose)
        if block.kind == "flow":
            return self._flow(block, loose)
        kind: Literal["exclusive", "parallel"] = "exclusive" if block.kind == "choice" else "parallel"
        split, join = self.gateway(kind, "split"), self.gateway(kind, "join")
        self.connect(loose, split)
        passed = sum(child.times for child in block.children)
        for child in block.children:
            label = _share(child.times, passed) if block.kind == "choice" else ""
            self.connect(self.block(child, _Loose(split, label)), join)
        return _Loose(join)

    def _loop(self, block: Block, loose: _Loose) -> _Loose:
        body, redo = block.children
        back, decide = self.gateway("exclusive", "join"), self.gateway("exclusive", "split")
        self.connect(loose, back)
        self.connect(self.block(body, _Loose(back)), decide)
        passed = block.times + redo.times
        self.connect(self.block(redo, _Loose(decide, _share(redo.times, passed))), back)
        return _Loose(decide, _share(block.times, passed))

    def _flow(self, block: Block, loose: _Loose) -> _Loose:
        """Un percorso: chi ha piu' provenienze le riceve da un incontro, chi ha piu' seguiti ha una decisione."""
        onward: dict[int | None, dict[int | None, int]] = {}
        arriving: dict[int | None, int] = {}
        for begin, end, times in block.links:
            onward.setdefault(begin, {})[end] = times
            arriving[end] = arriving.get(end, 0) + 1
        meeting = {end: self.gateway("exclusive", "join") for end, count in arriving.items() if count > 1}
        # Le frecce che aspettano un passo non ancora disegnato.
        waiting: dict[int | None, _Loose] = {}

        def leave(node: int | None, exit_: _Loose) -> None:
            ways = onward[node]
            if len(ways) > 1:
                split = self.gateway("exclusive", "split")
                self.connect(exit_, split)
            passed = sum(ways.values())
            for end, times in sorted(ways.items(), key=lambda way: -way[1]):
                way = _Loose(split, _share(times, passed)) if len(ways) > 1 else exit_
                if end in meeting:
                    self.connect(way, meeting[end])
                else:
                    waiting[end] = way

        leave(None, loose)
        for at in _reading_order(onward):
            entrance = _Loose(meeting[at]) if at in meeting else waiting[at]
            leave(at, self.block(block.children[at], entrance))
        return _Loose(meeting[None]) if None in meeting else waiting[None]


def _reading_order(onward: dict[int | None, dict[int | None, int]]) -> list[int]:
    """I nodi di un percorso dall'inizio in avanti, la strada piu' battuta prima: ognuno dopo uno che ci porta."""
    order: list[int] = []
    waiting: list[int | None] = [None]
    while waiting:
        for end in sorted(onward[waiting.pop(0)], key=lambda way: (way is None, way)):
            if end is not None and end not in order:
                order.append(end)
                waiting.append(end)
    return order


def _share(times: int, total: int) -> str:
    share = 100 * times / total if total else 0.0
    if 0 < share < 1:
        return "<1%"
    if 99 < share < 100:
        return ">99%"
    return f"{share:.0f}%"
