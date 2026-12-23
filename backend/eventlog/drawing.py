"""Dai blocchi scoperti in un log (``discovery``) al disegno BPMN che si apre nel canvas.

Il log dice il piano, il disegno lo fa il compilatore: lo stesso di ogni altro processo,
con la stessa notazione BPMN 2.0 e lo stesso controllo OMG al salvataggio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.compiler import build_bpmn_semantic_model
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
    #: Passo del log -> elemento del disegno: l'abbinamento non va indovinato dopo.
    elements: dict[str, str]


def draw(block: Block, *, name: str) -> Drawing:
    """Il BPMN dei blocchi, compilato e impaginato. Le strade di una scelta portano la loro quota di passaggi."""
    plan = plan_of(block, title=name)
    model = build_bpmn_semantic_model(process_id="Process_1", process_name=name, process=plan)
    compiled = {ref: node.id for node in model.flowNodes for ref in node.sourceRefs}
    return Drawing(
        apply_enterprise_layout(model, process_name=name),
        {step.label: compiled[f"steps:{step.id}"] for step in plan.steps},
    )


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


def _share(times: int, total: int) -> str:
    share = 100 * times / total if total else 0.0
    if 0 < share < 1:
        return "<1%"
    if 99 < share < 100:
        return ">99%"
    return f"{share:.0f}%"
