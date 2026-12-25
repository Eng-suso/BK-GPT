"""Il log a oggetti: un evento tocca uno o piu' oggetti, anche di tipi diversi (ADR-003).

E' il modello canonico. Il log con un caso solo, che i motori leggono, e' la sua vista dal
punto di vista di un tipo di oggetto (``project``): un caso per oggetto. Scegliere un punto
di vista perde qualcosa, e la vista dice sempre quanto: eventi lasciati fuori, eventi
presenti in piu' casi, casi che mescolano storie separate.

L'identita' di un evento e' la sua riga nel file (``source_row``): copiato in due casi la
conserva, cosi' chi somma lo conta una volta sola.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NamedTuple

from backend.eventlog.model import AttributeValue, CanonicalEvent, EventLog, Origin

#: Scritto nel file, dedotto dai dati, con piu' candidati, o non determinabile: uno dedotto non passa mai per certo.
Certainty = Literal["recorded", "inferred", "ambiguous", "unresolved"]


class ObjectRef(NamedTuple):
    """Lo stesso codice puo' essere un ordine e un fornitore: l'identita' e' tipo piu' codice."""

    type: str
    id: str


class EventObject(NamedTuple):
    """Un oggetto toccato da un evento, e con quale ruolo."""

    object: ObjectRef
    role: str = ""


class ObjectEvent(NamedTuple):
    """Una tupla e non una dataclass: se ne crea una per riga, e su un milione di righe si sente."""

    source_row: int
    activity: str
    end: datetime
    objects: tuple[EventObject, ...]
    attributes: dict[str, AttributeValue]
    start: datetime | None = None
    enabled: datetime | None = None
    resource: str | None = None
    role: str | None = None
    cost: float | None = None
    # Le sospensioni fra inizio e fine, se il log le registra: in quei periodi non si lavorava.
    pauses: tuple[tuple[datetime, datetime], ...] = ()


@dataclass(frozen=True, slots=True)
class ObjectLink:
    """Un legame fra due oggetti. Le date e la prova mancano se la fonte non le dice: non si ricavano."""

    source: ObjectRef
    target: ObjectRef
    role: str = ""
    since: datetime | None = None
    until: datetime | None = None
    certainty: Certainty = "recorded"
    evidence: str | None = None


@dataclass(frozen=True, slots=True)
class Integrity:
    """Che cosa non torna nei riferimenti. I legami verso oggetti non dichiarati restano fuori, contati qui."""

    event_links_to_nowhere: int = 0
    object_links_to_nowhere: int = 0
    repeated_event_links: int = 0
    repeated_object_links: int = 0
    events_without_objects: int = 0
    objects_without_events: int = 0


@dataclass(frozen=True, slots=True)
class ObjectLog:
    """Si costruisce con ``object_log``, che controlla i riferimenti."""

    origin: Origin
    events: tuple[ObjectEvent, ...]
    #: Ogni oggetto dichiarato, con i suoi attributi.
    objects: dict[ObjectRef, dict[str, AttributeValue]]
    links: tuple[ObjectLink, ...]
    integrity: Integrity
    source_name: str | None = None

    def types(self) -> dict[str, int]:
        """I tipi di oggetto, dal piu' numeroso."""
        return dict(Counter(ref.type for ref in self.objects).most_common())


def object_log(
    origin: Origin,
    events: Iterable[ObjectEvent],
    objects: dict[ObjectRef, dict[str, AttributeValue]],
    links: Iterable[ObjectLink] = (),
    *,
    source_name: str | None = None,
) -> ObjectLog:
    """Il log con i soli riferimenti che esistono e senza legami scritti due volte; il resto e' contato in ``integrity``."""
    nowhere = repeated = alone = 0
    used: set[ObjectRef] = set()
    # Gli eventi di uno stesso caso hanno di solito gli stessi oggetti: si controllano una volta.
    # Si riconoscono dall'identita' della tupla, che `checked` tiene viva: confrontarne il contenuto costa di piu'.
    checked: dict[int, tuple[tuple[EventObject, ...], tuple[EventObject, ...], int, int]] = {}
    kept_events: list[ObjectEvent] = []
    for event in events:
        found = checked.get(id(event.objects))
        if found is None:
            existing = [one for one in event.objects if one.object in objects]
            unique = tuple(dict.fromkeys(existing))
            found = checked[id(event.objects)] = (event.objects, unique, len(event.objects) - len(existing), len(existing) - len(unique))
            used.update(one.object for one in unique)
        _, kept, lost, twice = found
        nowhere += lost
        repeated += twice
        alone += not kept
        kept_events.append(event if len(kept) == len(event.objects) else event._replace(objects=kept))

    kept_links: dict[ObjectLink, None] = {}
    links_nowhere = links_repeated = 0
    for link in links:
        if link.source not in objects or link.target not in objects:
            links_nowhere += 1
        elif link in kept_links:
            links_repeated += 1
        else:
            kept_links[link] = None
    return ObjectLog(origin, tuple(kept_events), objects, tuple(kept_links), Integrity(
        event_links_to_nowhere=nowhere,
        object_links_to_nowhere=links_nowhere,
        repeated_event_links=repeated,
        repeated_object_links=links_repeated,
        events_without_objects=alone,
        objects_without_events=len(objects.keys() - used),
    ), source_name)


# --------------------------------------------------------------------------- #
# Punti di vista
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Loss:
    """Che cosa succede ai dati guardandoli da un tipo di oggetto solo."""

    #: Eventi che non toccano nessun oggetto del tipo: nella vista non ci sono.
    left_out: int = 0
    #: Eventi che ne toccano piu' d'uno, e le righe in piu' che ne nascono.
    copied: int = 0
    copies: int = 0
    #: Per altro tipo: i casi in cui la stessa attivita' torna su oggetti diversi di quel tipo.
    mixed_cases: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Projection:
    log: EventLog
    loss: Loss


@dataclass(frozen=True, slots=True)
class ObjectType:
    """Un tipo di oggetto del log: quanti sono e che cosa succede scegliendolo come punto di vista."""

    name: str
    #: E' il caso scelto dal consulente: da qui lo guardano oggi tutti i motori.
    is_case: bool
    columns: tuple[str, ...]
    objects: int
    events: int
    loss: Loss


class UnknownObjectType(ValueError):
    """Il log non ha oggetti di questo tipo."""


def project(log: ObjectLog, object_type: str, *, separate: str | None = None) -> Projection:
    """Il log con un caso per ogni oggetto del tipo, e quanto si perde a guardarlo cosi'.

    ``separate``: il tipo di oggetto di cui ogni caso tiene distinti i percorsi (``CanonicalEvent.documents``).

    Raises:
        UnknownObjectType: nel log non ci sono oggetti di quel tipo.
    """
    attributes = {ref.id: values for ref, values in log.objects.items() if ref.type == object_type}
    if not attributes:
        raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{object_type}».")
    viewed = _viewed(log, object_type)
    apart = _viewed(log, separate) if separate else [()] * len(log.events)
    events = tuple([
        CanonicalEvent(
            case, event.activity, event.end, event.start, event.enabled, event.resource, event.role, event.cost,
            event.attributes, event.source_row, event.pauses, documents,
        )
        for event, cases, documents in zip(log.events, viewed, apart, strict=True) for case in cases
    ])
    present = {event.case_id for event in events}
    return Projection(EventLog(
        origin=log.origin,
        events=events,
        case_attributes={case: values for case, values in attributes.items() if values and case in present},
        source_name=log.source_name,
    ), _loss(log, viewed, object_type))


def loss(log: ObjectLog, object_type: str) -> Loss:
    """Solo la perdita, senza costruire la vista."""
    return _loss(log, _viewed(log, object_type), object_type)


def _loss(log: ObjectLog, viewed: list[tuple[str, ...]], object_type: str) -> Loss:
    left_out = copied = copies = 0
    seen: dict[tuple[str, str, str], frozenset[str]] = {}
    mixed: dict[str, set[str]] = defaultdict(set)
    for event, cases in zip(log.events, viewed, strict=True):
        if len(event.objects) == 1 and cases:
            continue
        if not cases:
            left_out += 1
            continue
        copied += len(cases) > 1
        copies += len(cases) - 1
        for other, others in _others(event, object_type).items():
            for case in cases:
                if seen.setdefault((case, event.activity, other), others) != others:
                    mixed[other].add(case)
    return Loss(left_out, copied, copies, {other: len(cases) for other, cases in sorted(mixed.items())})


def _viewed(log: ObjectLog, object_type: str) -> list[tuple[str, ...]]:
    """Per ogni evento i suoi oggetti del tipo: i casi in cui compare. Con due ruoli lo stesso oggetto conta una volta."""
    known: dict[int, tuple[str, ...]] = {}  # per identita' della tupla, che il log tiene viva
    viewed: list[tuple[str, ...]] = []
    for event in log.events:
        cases = known.get(id(event.objects))
        if cases is None:
            cases = known[id(event.objects)] = tuple(dict.fromkeys(
                [one.object.id for one in event.objects if one.object.type == object_type]
            ))
        viewed.append(cases)
    return viewed


def _others(event: ObjectEvent, object_type: str) -> dict[str, frozenset[str]]:
    by_type: dict[str, set[str]] = defaultdict(set)
    for one in event.objects:
        if one.object.type != object_type:
            by_type[one.object.type].add(one.object.id)
    return {other: frozenset(ids) for other, ids in by_type.items()}


# --------------------------------------------------------------------------- #
# Cardinalita'
# --------------------------------------------------------------------------- #


class Relation(NamedTuple):
    source: str
    role: str
    target: str


@dataclass(frozen=True, slots=True)
class Cardinality:
    """Quanti oggetti si legano per lato, **osservati**: non e' la regola dichiarata dal cliente."""

    pairs: int
    most_targets: int
    most_sources: int

    @property
    def observed(self) -> Literal["1:1", "1:N", "N:1", "N:M"]:
        if self.most_sources == 1:
            return "1:1" if self.most_targets == 1 else "1:N"
        return "N:1" if self.most_targets == 1 else "N:M"


def cardinalities(log: ObjectLog) -> dict[Relation, Cardinality]:
    """Le relazioni scritte fra oggetti, per tipi e ruolo, dalla piu' numerosa. Quelle dedotte non contano."""
    pairs: dict[Relation, set[tuple[str, str]]] = defaultdict(set)
    for link in log.links:
        if link.certainty == "recorded":
            pairs[Relation(link.source.type, link.role, link.target.type)].add((link.source.id, link.target.id))
    return {
        relation: Cardinality(
            pairs=len(found),
            most_targets=max(Counter(source for source, _ in found).values()),
            most_sources=max(Counter(target for _, target in found).values()),
        )
        for relation, found in sorted(pairs.items(), key=lambda item: -len(item[1]))
    }
