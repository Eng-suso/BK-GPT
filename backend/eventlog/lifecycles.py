"""I cicli di vita di un log a oggetti: uno per tipo di oggetto, e le attivita' in cui si incontrano.

Un disegno solo per ordini, articoli e pacchi insieme non e' fedele: o ripete gli eventi, o ne perde, o
inventa un ordine fra storie separate. Come nelle reti di Petri a oggetti (van der Aalst e Berti, 2020) ogni
tipo ha qui il suo disegno, e l'attivita' che ne tocca piu' d'uno sta in quello di ognuno: li' si sincronizzano.

Il ciclo di vita di un tipo e' per definizione il log aperto da quel tipo (``seen_from``): stesse
esclusioni, stesso disegno, stessi numeri di chi lo importa scegliendolo come caso.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from backend.eventlog.drawing import Drawing, draw
from backend.eventlog.mapping import ColumnMapping, ObjectColumn, QualityReport, apply_mapping
from backend.eventlog.model import EventLog
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.readers import Table
from backend.eventlog.split import Detail, Part, Sketch, StepCases, cut_out, sketch
from backend.eventlog.workbench import Prepared

_MAX_NAME, _MAX_OBJECTS = 64, 20


@dataclass(frozen=True, slots=True)
class Lifecycle:
    """Un tipo di oggetto: quanti oggetti hanno una storia, e di quanti eventi e attivita'."""

    name: str
    is_case: bool
    objects: int
    events: int
    activities: int
    #: Per altro tipo: gli oggetti in cui la stessa attivita' torna su oggetti diversi di quel tipo (``Loss.mixed_cases``).
    mixed: dict[str, int]


@dataclass(frozen=True, slots=True)
class Touch:
    """Gli oggetti di un tipo in un'attivita'."""

    object_type: str
    #: Eventi dell'attivita' che ne toccano almeno uno, e quanti ne toccano piu' d'uno insieme.
    events: int
    several: int
    #: Il massimo in un evento solo.
    most: int


@dataclass(frozen=True, slots=True)
class Activity:
    name: str
    events: int
    #: Eventi che toccano almeno due tipi: qui i cicli di vita si sincronizzano davvero.
    together: int
    #: Dal tipo toccato piu' spesso.
    touches: tuple[Touch, ...]


@dataclass(frozen=True, slots=True)
class Lifecycles:
    #: Il caso scelto per primo, poi nell'ordine del file.
    types: tuple[Lifecycle, ...]
    #: Dalla piu' frequente.
    activities: tuple[Activity, ...]


@dataclass(frozen=True, slots=True)
class DrawnLifecycle:
    objects: int
    drawing: Drawing
    #: I passi del disegno con gli oggetti che li hanno, nell'ordine in cui di solito accadono, e quelli troppo rari per starci.
    steps: tuple[StepCases, ...]
    left_out: tuple[StepCases, ...]


def lifecycles(prepared: Prepared) -> Lifecycles:
    """I tipi di oggetto del log e le attivita' di ognuno; con un tipo solo, il caso."""
    known = prepared.answers.get(("lifecycles",))
    if known is None:
        known = prepared.answers["lifecycles",] = _read(prepared)
    return known


def draw_lifecycle(prepared: Prepared, *, object_type: str, detail: Detail) -> DrawnLifecycle:
    """Il disegno del ciclo di vita di un tipo di oggetto.

    Raises:
        UnknownObjectType: il log non ha oggetti di quel tipo.
        ValueError: nessun evento riguarda quegli oggetti.
    """
    key = ("lifecycle", object_type, detail)
    known = prepared.answers.get(key)
    if known is None:
        log, _ = _seen(prepared, _view(prepared, object_type))
        made = _sketch(log, object_type, detail)
        having: Counter[str] = Counter()
        places: Counter[str] = Counter()
        for paths in log.paths().values():
            first: dict[str, int] = {}
            for path in paths:
                for at, step in enumerate(path):
                    first[step] = min(at, first.get(step, at))
            having.update(first.keys())
            places.update(first)
        # Nell'ordine in cui di solito accadono: cosi' l'elenco si legge come il disegno.
        in_order = sorted(made.steps, key=lambda step: (places[step] / having[step], step))
        known = prepared.answers[key] = DrawnLifecycle(
            objects=len(log.cases()),
            drawing=draw(made.block, name=object_type),
            steps=tuple(StepCases(step, having[step]) for step in in_order),
            left_out=made.left_out,
        )
    return known


def cut_lifecycle(prepared: Prepared, *, object_type: str, detail: Detail) -> tuple[Part, ColumnMapping]:
    """Le righe del file che riguardano quel tipo, il loro disegno e il mapping con cui si leggono.

    Raises: come ``draw_lifecycle``.
    """
    view = _view(prepared, object_type)
    log, _ = _seen(prepared, view)
    if not log.events:
        raise _nothing(object_type)
    return cut_out(log, prepared.table, view, column=None, value=None, detail=detail), view


def seen_from(mapping: ColumnMapping, table: Table, object_type: str) -> ColumnMapping:
    """Lo stesso mapping con quel tipo di oggetto come caso; il caso di prima resta fra gli oggetti.

    Gli attributi del caso descrivono l'oggetto di prima: diventano dell'evento, e viceversa quelli del nuovo.

    Raises:
        UnknownObjectType: il log non ha oggetti di quel tipo.
    """
    if object_type == mapping.case_type():
        return mapping
    changed: dict[str, object] = {"separate": None}
    described = mapping.case_attributes + mapping.event_attributes
    if table.linked is not None:
        if object_type not in table.linked.types():
            raise _unknown(object_type)
        own = {table.header[at] for at, column in table.linked.columns.items() if column.type == object_type}
        changed |= {
            "case_id": (object_type,),
            "case_attributes": tuple(one for one in described if one.column in own),
            "event_attributes": tuple(one for one in described if one.column not in own),
        }
    else:
        chosen = next((one for one in mapping.objects if one.name == object_type), None)
        if chosen is None:
            raise _unknown(object_type)
        others = [one for one in mapping.objects if one is not chosen and one.name != chosen.column]
        # Un caso fatto di piu' colonne non e' una colonna: da qui non si puo' indicare come oggetto.
        if len(mapping.case_id) == 1 and mapping.case_id[0] not in {one.name for one in others}:
            others.insert(0, ObjectColumn(column=mapping.case_id[0], name=mapping.case_type()[:_MAX_NAME]))
        changed |= {
            "case_id": (chosen.column,), "objects": tuple(others[:_MAX_OBJECTS]), "case_attributes": (), "event_attributes": described,
        }
    return mapping.model_copy(update=changed)


def _view(prepared: Prepared, object_type: str) -> ColumnMapping:
    _, mapping, _ = prepared.mapped()
    return seen_from(mapping, prepared.table, object_type)


def _seen(prepared: Prepared, view: ColumnMapping) -> tuple[EventLog, QualityReport]:
    log, mapping, quality = prepared.mapped()
    return (log, quality) if view is mapping else apply_mapping(prepared.table, view)


def _sketch(log: EventLog, object_type: str, detail: Detail) -> Sketch:
    if not log.events:
        raise _nothing(object_type)
    return sketch(log, log.cases(), detail)


def object_names(prepared: Prepared) -> Iterator[str]:
    """I tipi di oggetto con almeno un evento, il caso per primo."""
    _, mapping, _ = prepared.mapped()
    linked = prepared.table.linked
    found = (name for name, (_, events) in linked.counts.items() if events) if linked else (one.name for one in mapping.objects)
    yield from dict.fromkeys((mapping.case_type(), *found))


def _read(prepared: Prepared) -> Lifecycles:
    _, mapping, _ = prepared.mapped()
    # Quanti tipi tocca ogni riga: un byte per riga, su un milione e mezzo di righe un insieme peserebbe cento volte tanto.
    types_on = bytearray(max(prepared.table.lines(), default=0) + 1)
    types: list[Lifecycle] = []
    touches: dict[str, list[Touch]] = {}
    events: Counter[str] = Counter()
    together: Counter[str] = Counter()
    for name in object_names(prepared):
        log, quality = _seen(prepared, _view(prepared, name))
        if not log.events:
            continue
        on_row = Counter(event.source_row for event in log.events)
        activity_of = {event.source_row: event.activity for event in log.events}
        touched: dict[str, list[int]] = {}
        for row, objects in on_row.items():
            assert row is not None
            activity = activity_of[row]
            events[activity] += types_on[row] == 0
            together[activity] += types_on[row] == 1
            types_on[row] = min(types_on[row] + 1, 2)
            counts = touched.setdefault(activity, [0, 0, 0])
            counts[0] += 1
            counts[1] += objects > 1
            counts[2] = max(counts[2], objects)
        for activity, (seen, several, most) in touched.items():
            touches.setdefault(activity, []).append(Touch(name, seen, several, most))
        mixed = next((one.loss.mixed_cases for one in quality.objects if one.is_case), {})
        types.append(Lifecycle(name, name == mapping.case_type(), len(log.cases()), len(on_row), len(touched), mixed))
    return Lifecycles(tuple(types), tuple(
        Activity(name, count, together[name], tuple(sorted(touches[name], key=lambda touch: -touch.events)))
        for name, count in sorted(events.items(), key=lambda item: (-item[1], item[0]))
    ))


def _unknown(object_type: str) -> UnknownObjectType:
    return UnknownObjectType(f"Il log non contiene oggetti di tipo «{object_type}».")


def _nothing(object_type: str) -> ValueError:
    return ValueError(f"Nessun evento riguarda gli oggetti di tipo «{object_type}»: niente da disegnare.")
