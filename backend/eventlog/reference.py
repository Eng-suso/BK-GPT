"""Il modello di riferimento di un processo ricavato da un log, e a quali riquadri del disegno corrisponde.

Un processo cosi' ha un modello solo, ricavato dai suoi casi (``adaptive``). Il disegno nel canvas ne e' una vista
semplificata (``views``): serve a leggere. Se un caso e' normale lo dice il modello, altrimenti un'attivita' tolta per
semplicita' farebbe sembrare irregolare chi la fa. Quando il consulente cambia il percorso, il disegno diventa la sua
regola e si confronta quello.

I due si parlano con i nomi delle attivita' del log: un riquadro e un'attivita' del modello sono la stessa cosa se
nel log hanno lo stesso nome. Due attivita' che il consulente ha abbinato allo stesso riquadro ne hanno uno solo.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace

from backend.eventlog.conformance import ConformanceResult, ElementDeviation, drawn_flow, repeated_steps, step_names
from backend.eventlog.discovery import Trace
from backend.eventlog.drawing import Drawing, outline
from backend.eventlog.model import EventLog
from backend.eventlog.split import sketch

Matches = Mapping[str, str | None]


def one_name(matches: Matches) -> dict[str, str]:
    """Il nome di ogni riquadro abbinato: quello della sua prima attivita'."""
    names: dict[str, str] = {}
    for activity, element in sorted(matches.items()):
        if element is not None:
            names.setdefault(element, activity)
    return names


def reference_model(log: EventLog, matches: Matches) -> Drawing:
    """Il modello di tutti i casi del log, senza posizioni: non si mostra, si confronta."""
    names = one_name(matches)
    same = {activity: names[element] for activity, element in matches.items() if element is not None and names[element] != activity}
    if same:
        log = replace(log, events=tuple(
            replace(event, activity=same[event.activity]) if event.activity in same else event for event in log.events
        ))
    return outline(sketch(log, log.cases(), "detailed").block, name="Riferimento")


def still_as_drawn(first_xml: str, now_xml: str) -> bool:
    """Se il percorso e' ancora quello ricavato dal log: nomi, posizioni e descrizioni possono essere cambiati."""
    return drawn_flow(first_xml) == drawn_flow(now_xml)


@dataclass(frozen=True, slots=True)
class Reference:
    """Il modello, letto da un log i cui passi sono abbinati al disegno."""

    model: Drawing
    #: Riquadro del disegno -> nome dell'attivita' nel modello.
    names: Mapping[str, str]
    bpmn_xml: str

    def named(self, matches: Matches) -> dict[str, str]:
        """Le attivita' di un log -> i loro nomi nel modello. Chi non ha un riquadro tiene il suo."""
        same = repeated_steps(self.bpmn_xml, self.names)
        return {
            activity: activity if box is None else self.names.get(same.get(box, box), activity) for activity, box in matches.items()
        }

    def matches(self, matches: Matches) -> dict[str, str | None]:
        """Le attivita' di un log -> gli elementi del modello."""
        return {activity: self.model.elements.get(name) for activity, name in self.named(matches).items()}

    def on_drawing(self, result: ConformanceResult) -> tuple[ConformanceResult, frozenset[str]]:
        """Il confronto con il modello detto con i riquadri del disegno, e gli elementi che nel disegno non ci sono."""
        boxes = {self.model.elements[name]: box for box, name in self.names.items() if name in self.model.elements}

        labels = step_names(self.bpmn_xml)

        def box(element: str) -> str:
            return boxes.get(element) or f"model:{element}"

        def said(one: ElementDeviation) -> ElementDeviation:
            name = labels.get(box(one.element_id)) or (one.name if one.name != one.element_id else box(one.element_id))
            return replace(one, element_id=box(one.element_id), name=name)

        hidden = frozenset(box(one.element_id) for one in result.deviations if one.element_id not in boxes)
        return replace(
            result,
            deviations=tuple(map(said, result.deviations)),
            variants=tuple(replace(one, out_of_order=tuple(map(box, one.out_of_order)), waiting=tuple(map(box, one.waiting)))
                           for one in result.variants),
        ), hidden


@dataclass(frozen=True, slots=True)
class HiddenStep:
    """Un'attivita' del modello che il disegno non mostra, e fra quali riquadri si fa di solito (``None``: l'inizio o la fine)."""

    activity: str
    cases: int
    after: str | None
    before: str | None


def hidden_steps(paths: Counter[Trace], reference: Collection[str], shown: Collection[str]) -> tuple[HiddenStep, ...]:
    """Le attivita' del modello che non stanno fra quelle mostrate, dalla piu' frequente."""
    having: Counter[str] = Counter()
    between: dict[str, Counter[tuple[str | None, str | None]]] = {}
    for trace, times in paths.items():
        having.update(dict.fromkeys(trace, times))
        after = None
        waiting: list[str] = []
        for step in (*trace, None):
            if step is not None and step not in shown:
                waiting.append(step)
                continue
            for hidden in waiting:
                between.setdefault(hidden, Counter())[after, step] += times
            after, waiting = step, []
    found = []
    for step in sorted(set(reference) - set(shown), key=lambda step: (-having[step], step)):
        if having[step]:
            (after, before), _ = between[step].most_common(1)[0]
            found.append(HiddenStep(step, having[step], after, before))
    return tuple(found)
