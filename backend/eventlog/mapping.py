"""Il mapping completo: da una tabella qualsiasi all'event log canonico.

Il consulente dice che cosa significa ogni colonna (``ColumnMapping``); qui si
applica, riga per riga, e si registra tutto cio' che non torna nel report di
qualita'. Nessuna riga sparisce in silenzio: ogni esclusione ha un codice, un
conteggio e le prime righe del file in cui succede.

Due forme di timestamp:
- ``start`` + ``end``: una riga per esecuzione, con inizio e fine;
- ``timestamp`` + ``lifecycle``: una riga per transizione (start/complete), come
  in XES; le coppie si ricompongono per caso e attivita', in ordine.
Con solo ``end`` (o solo transizioni complete) l'inizio resta ignoto.
"""

from __future__ import annotations

import gc
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.coverage import cut_cases, outside_dates, outside_usual, usual_period
from backend.eventlog.linked import LinkedRows
from backend.eventlog.model import AttributeValue, CanonicalEvent, EventLog
from backend.eventlog.objects import EventObject, ObjectEvent, ObjectLog, ObjectRef, ObjectType, loss, object_log, project
from backend.eventlog.ocel import Broken
from backend.eventlog.readers import FIRST_ROW, PROGRESS_ROWS, OnProgress, Table

AttributeType = Literal["number", "text", "category", "date"]
_START_WORDS = {"start", "begin", "started", "inizio", "avvio"}
_COMPLETE_WORDS = {"complete", "completed", "end", "fine", "completato"}
_SAMPLE_ROWS = 5


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AttributeColumn(_Spec):
    column: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=64)
    type: AttributeType = "text"


class ObjectColumn(_Spec):
    """Un'altra cosa a cui l'evento si riferisce, oltre al caso: una fattura, un fornitore, un macchinario."""

    column: str = Field(min_length=1)
    # Si legge nelle analisi e si salva: niente nomi vuoti, niente carattere nullo (Postgres lo rifiuta).
    name: str = Field(max_length=64, pattern=r"^[^\x00]*[^\x00\s][^\x00]*$")


class TimestampFormat(_Spec):
    """``pattern`` alla strftime (es. ``%d/%m/%Y %H:%M``); vuoto = ISO 8601.

    I timestamp senza fuso si leggono in ``timezone``; quelli con il fuso lo tengono.
    """

    pattern: str | None = None
    timezone: str = "Europe/Rome"

    @model_validator(mode="after")
    def _known_zone(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"fuso orario sconosciuto: {self.timezone}") from exc
        return self


class NumberFormat(_Spec):
    decimal: Literal[".", ","] = "."
    thousands: Literal["", ".", ",", " ", "'"] = ""

    @model_validator(mode="after")
    def _distinct(self):
        if self.decimal == self.thousands:
            raise ValueError("separatore decimale e delle migliaia devono essere diversi")
        return self


class Period(_Spec):
    """Le date, comprese, dentro cui un caso deve stare per intero. Vuota = senza limite."""

    since: date | None = None
    until: date | None = None

    @model_validator(mode="after")
    def _in_order(self):
        if self.since and self.until and self.since > self.until:
            raise ValueError("la data di inizio del periodo viene dopo quella di fine")
        return self


class ColumnMapping(_Spec):
    """Che cosa significa ogni colonna della tabella."""

    case_id: tuple[str, ...] = Field(min_length=1)
    activity: tuple[str, ...] = Field(min_length=1)
    start: str | None = None
    end: str | None = None
    # Quando l'attivita' e' diventata eseguibile, se la fonte lo registra.
    enable: str | None = None
    timestamp: str | None = None
    lifecycle: str | None = None
    resource: str | None = None
    role: str | None = None
    cost: str | None = None
    case_attributes: tuple[AttributeColumn, ...] = ()
    event_attributes: tuple[AttributeColumn, ...] = ()
    objects: tuple[ObjectColumn, ...] = Field(default=(), max_length=20)
    timestamps: TimestampFormat = TimestampFormat()
    numbers: NumberFormat = NumberFormat()
    # Separatore quando caso o attivita' vengono da piu' colonne.
    joiner: str = Field(default=" · ", max_length=5)
    # Gli eventi uguali per caso, attivita', momento e risorsa sono copie: lo decide il consulente.
    merge_repeated: bool = False
    # Righe uguali in ogni colonna: copie dell'export (una sola) o eventi distinti che il file
    # non distingue, come due righe della stessa bolla. Lo decide il consulente.
    keep_identical: bool = False
    # Quali casi entrano nell'analisi: il periodo e i casi tagliati ai bordi li sceglie il consulente.
    period: Period | None = None
    drop_cut_cases: bool = False

    @model_validator(mode="after")
    def _one_time_shape(self):
        by_interval = self.end is not None
        by_transition = self.timestamp is not None
        if by_interval == by_transition:
            raise ValueError("indica o la colonna di fine (con inizio facoltativo) o timestamp e ciclo di vita")
        if by_interval and self.lifecycle:
            raise ValueError("il ciclo di vita si usa con la colonna timestamp, non con inizio e fine")
        if by_transition and self.start:
            raise ValueError("con timestamp e ciclo di vita non serve la colonna di inizio")
        names = [a.name for a in self.case_attributes + self.event_attributes]
        duplicated = sorted({n for n in names if names.count(n) > 1})
        if duplicated:
            raise ValueError(f"attributi con lo stesso nome: {', '.join(duplicated)}")
        types = [self.case_type(), *(item.name for item in self.objects)]
        repeated = sorted({name for name in types if types.count(name) > 1})
        if repeated:
            raise ValueError(f"oggetti con lo stesso nome: {', '.join(repeated)}")
        if self.case_id in {(item.column,) for item in self.objects}:
            raise ValueError("la colonna del caso è già un oggetto: non serve aggiungerla")
        return self

    def case_type(self) -> str:
        """Il caso visto come tipo di oggetto: ha il nome delle sue colonne."""
        return self.joiner.join(self.case_id).replace("\x00", "")

    def structure(self) -> set[str]:
        """Le colonne che dicono quale caso, quale passo e quando: non descrivono il caso."""
        times = (self.start, self.enable, self.end, self.timestamp, self.lifecycle)
        return {*self.case_id, *self.activity, *(column for column in times if column)}

    def columns(self) -> set[str]:
        used = {*self.case_id, *self.activity}
        used |= {c for c in (self.start, self.enable, self.end, self.timestamp, self.lifecycle, self.resource, self.role, self.cost) if c}
        used |= {a.column for a in self.case_attributes + self.event_attributes}
        used |= {item.column for item in self.objects}
        return used


# --------------------------------------------------------------------------- #
# Report di qualita'
# --------------------------------------------------------------------------- #

IssueCode = Literal[
    "missing_case_id",
    "missing_activity",
    "missing_timestamp",
    "unreadable_timestamp",
    "end_before_start",
    "duplicate_event",
    "kept_identical",
    "possible_duplicate",
    "merged_duplicate",
    "unpaired_start",
    "unknown_lifecycle",
    "unreadable_number",
    "unreadable_date",
    "case_attribute_conflict",
    "date_outside_period",
    "dropped_outside_period",
    "cut_at_start",
    "cut_at_end",
    "dropped_cut",
    "outside_viewpoint",
    "in_several_cases",
    "event_link_to_nowhere",
    "object_link_to_nowhere",
    "link_from_nowhere",
    "repeated_event_link",
    "repeated_object_link",
    "repeated_event_id",
    "repeated_object_id",
    "undeclared_type",
    "undeclared_attribute",
]

_MESSAGES: dict[IssueCode, str] = {
    "missing_case_id": "Righe senza identificativo del caso: escluse.",
    "missing_activity": "Righe senza attività: escluse.",
    "missing_timestamp": "Righe senza timestamp di fine: escluse.",
    "unreadable_timestamp": "Timestamp non leggibili con il formato indicato: righe escluse.",
    "end_before_start": "Fine precedente all'inizio: righe escluse.",
    "duplicate_event": "Righe uguali in ogni colonna: tenuta una sola.",
    "kept_identical": "Righe uguali in ogni colonna: tenute tutte, per scelta del consulente.",
    "possible_duplicate": "Eventi con lo stesso caso, attività, momento e risorsa, ma altri dati diversi: tenuti tutti.",
    "merged_duplicate": "Eventi con lo stesso caso, attività, momento e risorsa: tenuto uno solo, per scelta del consulente.",
    "unpaired_start": "Inizi senza completamento: esecuzioni non concluse, escluse.",
    "unknown_lifecycle": "Valori del ciclo di vita diversi da inizio/completamento: righe escluse.",
    "unreadable_number": "Numeri non leggibili: valore lasciato vuoto.",
    "unreadable_date": "Date negli attributi non leggibili: valore lasciato vuoto.",
    "case_attribute_conflict": "Attributo del caso con valori diversi nello stesso caso: tenuto il primo.",
    "date_outside_period": "Casi con una data lontana dal resto del log: tenuti.",
    "dropped_outside_period": "Righe dei casi con date fuori dal periodo scelto: escluse, per scelta del consulente.",
    "cut_at_start": "Casi probabilmente già iniziati prima dell'estrazione: tenuti.",
    "cut_at_end": "Casi probabilmente ancora aperti alla fine dell'estrazione: tenuti.",
    "dropped_cut": "Righe dei casi tagliati ai bordi: escluse, per scelta del consulente.",
    "outside_viewpoint": "Eventi che non riguardano l'oggetto scelto come caso: fuori da questa analisi.",
    "in_several_cases": "Eventi che riguardano più casi insieme: presenti in ognuno.",
    "event_link_to_nowhere": "Collegamenti di un evento a un oggetto che il file non contiene: ignorati.",
    "object_link_to_nowhere": "Collegamenti fra oggetti verso un oggetto che il file non contiene: ignorati.",
    "link_from_nowhere": "Collegamenti scritti per un evento o un oggetto che il file non contiene: ignorati.",
    "repeated_event_link": "Collegamenti di un evento scritti due volte: contati una volta.",
    "repeated_object_link": "Collegamenti fra oggetti scritti due volte: contati una volta.",
    "repeated_event_id": "Eventi con un identificativo già usato: tenuto il primo.",
    "repeated_object_id": "Oggetti con un identificativo già usato: tenuto il primo.",
    "undeclared_type": "Tipi usati ma non dichiarati nel file: letti lo stesso.",
    "undeclared_attribute": "Attributi usati ma non dichiarati nel file: letti come testo.",
}
_EXCLUDING: set[IssueCode] = {
    "missing_case_id", "missing_activity", "missing_timestamp", "unreadable_timestamp",
    "end_before_start", "duplicate_event", "merged_duplicate", "unpaired_start", "unknown_lifecycle",
    "dropped_outside_period", "dropped_cut", "outside_viewpoint", "repeated_event_id",
}


@dataclass(slots=True)
class Issue:
    code: IssueCode
    message: str
    count: int = 0
    rows: list[int] = field(default_factory=list)
    excludes_rows: bool = False


@dataclass(slots=True)
class QualityReport:
    rows_read: int
    events: int
    cases: int
    activities: int
    resources: int
    period_start: datetime | None
    period_end: datetime | None
    events_without_start: int
    issues: list[Issue]
    #: Prima e ultima data senza quelle isolate: il periodo da proporre al consulente.
    usual_start: datetime | None = None
    usual_end: datetime | None = None
    #: I tipi di oggetto del log, il caso per primo.
    objects: tuple[ObjectType, ...] = ()

    @property
    def rows_excluded(self) -> int:
        return sum(issue.count for issue in self.issues if issue.excludes_rows)


class _Issues:
    def __init__(self) -> None:
        self._by_code: dict[IssueCode, Issue] = {}

    def add(self, code: IssueCode, row: int, times: int = 1) -> None:
        issue = self._by_code.setdefault(
            code, Issue(code=code, message=_MESSAGES[code], excludes_rows=code in _EXCLUDING)
        )
        issue.count += times
        if row and len(issue.rows) < _SAMPLE_ROWS:
            issue.rows.append(row)

    def add_broken(self, code: IssueCode, found: Broken) -> None:
        self.add(code, 0, found.count)
        self._by_code[code].rows += [position - 1 + FIRST_ROW for position in found.events]

    def all(self) -> list[Issue]:
        return sorted(self._by_code.values(), key=lambda issue: (-issue.count, issue.code))


# --------------------------------------------------------------------------- #
# Applicazione del mapping
# --------------------------------------------------------------------------- #


class MappingError(ValueError):
    """Il mapping non si applica a questa tabella (colonne assenti)."""


def check_columns(mapping: ColumnMapping, columns: Iterable[str]) -> None:
    """Raises: MappingError se il mapping cita colonne che il file non ha."""
    missing = sorted(mapping.columns() - set(columns))
    if missing:
        raise MappingError(f"Colonne non presenti nel file: {', '.join(missing)}.")


_pauses = 0
_pause = threading.Lock()


@contextmanager
def _without_cycle_collector() -> Iterator[None]:
    """Il raccoglitore di cicli fermo mentre nascono gli eventi.

    Sono milioni, restano tutti e non formano cicli: lui li ripassa di continuo senza liberare niente, ed era
    meta' del tempo. Vale per tutto il processo, quindi con piu' log insieme riparte quando finisce l'ultimo.
    """
    global _pauses
    with _pause:
        if _pauses == 0 and not gc.isenabled():
            paused = False  # lo ha fermato qualcun altro: non tocca a noi riaccenderlo
        else:
            paused = True
            _pauses += 1
            gc.disable()
    try:
        yield
    finally:
        if paused:
            with _pause:
                _pauses -= 1
                if _pauses == 0:
                    gc.enable()


@_without_cycle_collector()
def apply_mapping(
    table: Table,
    mapping: ColumnMapping,
    *,
    source_name: str | None = None,
    on_progress: OnProgress | None = None,
) -> tuple[EventLog, QualityReport]:
    check_columns(mapping, table.header)
    linked = table.linked
    if linked is not None:
        _check_viewpoint(mapping, linked)
    index = {name: position for position, name in enumerate(table.header)}
    zone = ZoneInfo(mapping.timestamps.timezone)
    issues = _Issues()

    def cell(row: tuple[str, ...], column: str | None) -> str:
        return row[index[column]].strip() if column else ""

    def joined(row: tuple[str, ...], columns: tuple[str, ...]) -> str:
        parts = [cell(row, column) for column in columns]
        return mapping.joiner.join(parts) if all(parts) else ""

    def own_cell(position: int, case_id: str) -> Callable[[tuple[str, ...], str | None], str]:
        """La cella dal punto di vista di un caso: una riga che ne tocca due ha per ognuno il suo valore."""
        assert linked is not None

        def read(row: tuple[str, ...], column: str | None) -> str:
            own = linked.own(position, index[column], case_id) if column else ""
            return cell(row, column) if own is None else own

        return read

    def described(known: dict[str, AttributeValue], read: Callable[..., str], row: tuple[str, ...], line: int) -> None:
        for name, value in _attributes(row, mapping.case_attributes, read, mapping, zone, issues, line).items():
            if name in known and known[name] != value:
                issues.add("case_attribute_conflict", line)
            else:
                known.setdefault(name, value)

    # La stessa data scritta uguale torna su molte righe: si legge una volta.
    moments: dict[str, datetime | None] = {}

    def moment(value: str) -> datetime | None:
        if value not in moments:
            moments[value] = _parse_time(value, mapping.timestamps.pattern, zone)
        return moments[value]

    # Due elenchi paralleli e non coppie: su un milione di righe un oggetto in piu' per riga si sente.
    raw: list[ObjectEvent] = []
    transitions: list[str | None] = []
    case_type = mapping.case_type()
    objects: dict[ObjectRef, dict[str, AttributeValue]] = {ref: {} for ref in linked.refs.values()} if linked else {}
    # Gli eventi con gli stessi oggetti condividono lo stesso riferimento, non una copia a testa.
    # Accanto, gli attributi del caso: una ricerca sola per riga.
    touched: dict[str | tuple[str, ...], tuple[tuple[EventObject, ...], dict[str, AttributeValue]]] = {}
    added: dict[tuple[tuple[EventObject, ...], tuple[EventObject, ...]], tuple[EventObject, ...]] = {}
    object_types = (case_type, *(item.name for item in mapping.objects))
    seen: set[tuple[str, ...]] = set()
    identical: set[int] = set()

    for position, row in enumerate(table.rows):
        line = position + FIRST_ROW
        if on_progress is not None and position % PROGRESS_ROWS == 0:
            on_progress(position / len(table.rows))
        case_id = joined(row, mapping.case_id)
        activity = joined(row, mapping.activity)
        if not case_id and linked is None:
            issues.add("missing_case_id", line)
            continue
        if not activity:
            issues.add("missing_activity", line)
            continue

        time_column = mapping.end or mapping.timestamp
        raw_time = cell(row, time_column)
        if not raw_time:
            issues.add("missing_timestamp", line)
            continue
        when = moment(raw_time)
        if when is None:
            issues.add("unreadable_timestamp", line)
            continue
        start = None
        if mapping.start and cell(row, mapping.start):
            start = moment(cell(row, mapping.start))
            if start is None:
                issues.add("unreadable_timestamp", line)
                continue
            if start > when:
                issues.add("end_before_start", line)
                continue

        enabled = None
        if mapping.enable and cell(row, mapping.enable):
            enabled = moment(cell(row, mapping.enable))
            if enabled is None:
                issues.add("unreadable_timestamp", line)
                continue

        transition: str | None = None
        if mapping.lifecycle:
            lifecycle = cell(row, mapping.lifecycle).lower()
            if lifecycle in _START_WORDS:
                transition = "start"
            elif lifecycle in _COMPLETE_WORDS or lifecycle == "":
                transition = "complete"
            else:
                issues.add("unknown_lifecycle", line)
                continue

        # Una riga e' una copia solo se e' uguale in tutte le colonne del file, anche in
        # quelle non mappate: due consegne registrate insieme differiscono magari solo li'.
        # In un log OCEL ogni evento ha il suo identificativo: due uguali sono due eventi.
        if linked is None and row in seen:
            # Chi unisce gli eventi ripetuti non puo' tenere anche le righe uguali.
            if mapping.merge_repeated or not mapping.keep_identical:
                issues.add("duplicate_event", line)
                continue
            issues.add("kept_identical", line)
            identical.add(line)
        seen.add(row)

        cost = None
        if mapping.cost and cell(row, mapping.cost):
            cost = parse_number(cell(row, mapping.cost), mapping.numbers)
            if cost is None:
                issues.add("unreadable_number", line)

        attributes = _attributes(row, mapping.event_attributes, cell, mapping, zone, issues, line)
        if linked is not None:
            concerned = linked.events[position]
            if mapping.objects:
                extra = tuple([
                    EventObject(ObjectRef(item.name, code)) for item in mapping.objects if (code := cell(row, item.column))
                ])
                objects.update({one.object: {} for one in extra if one.object not in objects})
                concerned = added.setdefault((concerned, extra), concerned + extra)
            if mapping.case_attributes:
                for case in dict.fromkeys([one.object for one in concerned if one.object.type == case_type]):
                    described(objects[case], own_cell(position, case.id), row, line)
        else:
            codes = (case_id, *[cell(row, item.column) for item in mapping.objects]) if mapping.objects else case_id
            found = touched.get(codes)
            if found is None:
                refs = tuple([
                    ObjectRef(name, code)
                    for name, code in zip(object_types, codes if isinstance(codes, tuple) else (codes,), strict=True) if code
                ])
                for ref in refs:
                    objects.setdefault(ref, {})
                found = touched[codes] = (tuple([EventObject(ref) for ref in refs]), objects[refs[0]])
            concerned, known = found
            if mapping.case_attributes:
                described(known, cell, row, line)

        raw.append(ObjectEvent(
            source_row=line,
            activity=activity,
            end=when,
            objects=concerned,
            start=start,
            enabled=enabled,
            resource=cell(row, mapping.resource) or None,
            role=cell(row, mapping.role) or None,
            cost=cost,
            attributes=attributes,
        ))
        transitions.append(transition)

    happened = _pair_transitions(raw, transitions, issues, by_case=linked is None) if mapping.lifecycle else raw
    outside: set[int] = set()
    if linked is not None:
        outside = {event.source_row for event in happened if all(one.object.type != case_type for one in event.objects)}
    happened = _repeated_events(happened, issues, merge=mapping.merge_repeated, identical=identical, outside=outside)
    if objects:
        whole = object_log("real", happened, objects, source_name=source_name)
        seen_by_case = project(whole, case_type).log
    else:
        whole = object_log("real", (), {}, source_name=source_name)
        seen_by_case = EventLog("real", (), source_name=source_name)
    if linked is not None:
        for code, broken in linked.broken.items():
            issues.add_broken(code, broken)
        for event in whole.events:
            if event.source_row in outside:
                issues.add("outside_viewpoint", event.source_row)
            elif len(event.objects) > 1 and len({one.object for one in event.objects if one.object.type == case_type}) > 1:
                issues.add("in_several_cases", event.source_row)
    events, usual = _covered_events(list(seen_by_case.events), mapping, zone, issues)
    kept = {event.case_id for event in events}
    log = EventLog(
        origin="real",
        events=tuple(events),
        case_attributes={case: values for case, values in seen_by_case.case_attributes.items() if case in kept},
        source_name=source_name,
    )
    report = _report(table, log, issues, usual)
    if linked is not None and "repeated_event_id" in linked.broken:
        report.rows_read += linked.broken["repeated_event_id"].count
    report.objects = _object_types(whole, mapping, {event.source_row for event in events} | outside, linked)
    return log, report


def _check_viewpoint(mapping: ColumnMapping, linked: LinkedRows) -> None:
    """Raises: MappingError se il caso non e' un tipo di oggetto del file, o un oggetto aggiunto ne ripete uno."""
    types = linked.types()
    if mapping.case_type() not in types:
        raise MappingError(f"In un log a oggetti il caso è un tipo di oggetto del file: {', '.join(types)}.")
    repeated = [item.name for item in mapping.objects if item.name in types or item.column in types]
    if repeated:
        raise MappingError(f"Oggetti già presenti nel file: {', '.join(repeated)}.")


def _object_types(
    whole: ObjectLog, mapping: ColumnMapping, rows: set[int | None], linked: LinkedRows | None
) -> tuple[ObjectType, ...]:
    """I tipi di oggetto negli eventi rimasti dopo le esclusioni, il caso per primo."""
    if not (mapping.objects or linked) or not rows:
        return ()
    events = [event for event in whole.events if event.source_row in rows]
    kept = object_log(whole.origin, events, {one.object: {} for event in events for one in event.objects})
    # Un file che dichiara i suoi oggetti dice anche quelli che nessun evento tocca.
    counted = whole.types() if linked else kept.types()
    written = {name: (name,) for name in linked.types()} if linked else {}
    columns = {mapping.case_type(): mapping.case_id, **written, **{item.name: (item.column,) for item in mapping.objects}}
    found = []
    for name, source in columns.items():
        lost = loss(kept, name)
        found.append(ObjectType(
            name=name, is_case=name == mapping.case_type(), columns=source, objects=counted.get(name, 0),
            events=len(events) - lost.left_out, loss=lost,
        ))
    return tuple(found)


def _covered_events(
    events: list[CanonicalEvent], mapping: ColumnMapping, zone: ZoneInfo, issues: _Issues
) -> tuple[list[CanonicalEvent], tuple[datetime, datetime] | None]:
    """Segnala date isolate e casi tagliati ai bordi, o li toglie se il consulente lo ha scelto."""
    usual = usual_period(events)

    def cases() -> dict[str, list[CanonicalEvent]]:
        return EventLog(origin="real", events=tuple(events)).cases()

    def without(dropped: set[str], code: IssueCode) -> list[CanonicalEvent]:
        for event in events:
            if event.case_id in dropped:
                issues.add(code, event.source_row or 0)
        return [event for event in events if event.case_id not in dropped]

    if mapping.period is not None:
        events = without(outside_dates(cases(), mapping.period.since, mapping.period.until, zone), "dropped_outside_period")
    elif usual is not None:
        for event in outside_usual(cases(), usual).values():
            issues.add("date_outside_period", event.source_row or 0)

    kept = cases()
    # Dopo aver scelto un periodo il bordo e' quello dei casi rimasti.
    at_start, at_end = cut_cases(kept, usual_period(events) if mapping.period else usual)
    if mapping.drop_cut_cases:
        return without(at_start | at_end, "dropped_cut"), usual
    for case in kept:
        if case in at_start:
            issues.add("cut_at_start", kept[case][0].source_row or 0)
        if case in at_end:
            issues.add("cut_at_end", kept[case][-1].source_row or 0)
    return events, usual


def _pair_transitions(
    raw: list[ObjectEvent], transitions: list[str | None], issues: _Issues, *, by_case: bool
) -> list[ObjectEvent]:
    """Ricompone start/complete per caso e attivita', nell'ordine del tempo.

    Senza ``by_case`` il file elenca lui gli oggetti di ogni evento: inizio e fine devono riguardare gli stessi.
    """
    open_starts: dict[tuple[EventObject | tuple[EventObject, ...], str], list[ObjectEvent]] = defaultdict(list)
    events: list[ObjectEvent] = []
    for event, transition in sorted(zip(raw, transitions, strict=True), key=lambda item: (item[0].end, item[0].source_row)):
        # Il caso e' sempre il primo; gli altri oggetti possono comparire solo alla fine.
        key = (event.objects[0] if by_case else event.objects, event.activity)
        if transition == "start":
            open_starts[key].append(event)
        elif open_starts[key]:
            events.append(_started(event, open_starts[key].pop(0)))
        else:
            events.append(event)
    for pending in open_starts.values():
        for event in pending:
            issues.add("unpaired_start", event.source_row)
    return events


def _started(event: ObjectEvent, start: ObjectEvent) -> ObjectEvent:
    """Il completamento con l'inizio dell'altra riga, e i dati che solo quella aveva."""
    return event._replace(
        start=start.end,
        objects=event.objects if event.objects == start.objects else tuple(dict.fromkeys(event.objects + start.objects)),
        enabled=event.enabled or start.enabled,
        resource=event.resource or start.resource,
        role=event.role or start.role,
        cost=event.cost if event.cost is not None else start.cost,
        attributes={**start.attributes, **event.attributes},
    )


def _repeated_events(
    events: list[ObjectEvent], issues: _Issues, *, merge: bool, identical: set[int], outside: set[int]
) -> list[ObjectEvent]:
    """Gli eventi che si distinguono solo per gli altri dati della riga: segnalati, o uniti se ``merge``.

    ``identical`` sono le righe uguali in tutto che il consulente ha tenuto: sono gia' segnalate. ``outside`` quelle
    che non riguardano il caso scelto: l'analisi non le usa.
    """
    seen: set[tuple] = set()
    kept: list[ObjectEvent] = []
    for event in events:
        if event.source_row in outside:
            kept.append(event)
            continue
        key = (event.objects, event.activity, event.start, event.end, event.resource)
        if key in seen:
            if merge:
                issues.add("merged_duplicate", event.source_row)
                continue
            if event.source_row not in identical:
                issues.add("possible_duplicate", event.source_row)
        seen.add(key)
        kept.append(event)
    return kept


def _attributes(row, columns, cell, mapping: ColumnMapping, zone: ZoneInfo, issues: _Issues, line: int) -> dict[str, AttributeValue]:
    values: dict[str, AttributeValue] = {}
    for attribute in columns:
        raw = cell(row, attribute.column)
        if not raw:
            continue
        if attribute.type == "number":
            number = parse_number(raw, mapping.numbers)
            if number is None:
                issues.add("unreadable_number", line)
                continue
            values[attribute.name] = number
        elif attribute.type == "date":
            moment = _parse_time(raw, mapping.timestamps.pattern, zone)
            if moment is None:
                issues.add("unreadable_date", line)
                continue
            values[attribute.name] = moment
        else:
            values[attribute.name] = raw
    return values


def _parse_time(raw: str, pattern: str | None, zone: ZoneInfo) -> datetime | None:
    try:
        moment = datetime.strptime(raw, pattern) if pattern else datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=zone)


#: Anche con l'esponente: Excel e molti gestionali scrivono 28 milioni «2.8E7».
_NUMBER = re.compile(r"^[+-]?\d+(\.\d+)?([eE][+-]?\d{1,2})?$")


def parse_number(raw: str, numbers: NumberFormat) -> float | None:
    """Il numero scritto nel formato del file, o ``None`` se non e' un numero."""
    text = raw.replace(" ", " ").strip()
    if numbers.thousands and numbers.thousands in text and "e" in text.casefold():
        return None  # con l'esponente le migliaia non si separano: «2.8E7» qui diventerebbe 280 milioni
    if numbers.thousands:
        text = text.replace(numbers.thousands, "")
    if numbers.decimal == ",":
        text = text.replace(",", ".")
    text = text.replace(" ", "")
    return float(text) if _NUMBER.match(text) else None


def _report(table: Table, log: EventLog, issues: _Issues, usual: tuple[datetime, datetime] | None) -> QualityReport:
    starts = [event.start for event in log.events if event.start]
    ends = [event.end for event in log.events]
    return QualityReport(
        rows_read=len(table.rows),
        events=len(log.events),
        cases=len({event.case_id for event in log.events}),
        activities=len(log.activities()),
        resources=len(log.resources()),
        period_start=min(starts + ends) if ends else None,
        period_end=max(ends) if ends else None,
        events_without_start=sum(1 for event in log.events if event.start is None),
        issues=issues.all(),
        usual_start=usual[0] if usual else None,
        usual_end=usual[1] if usual else None,
    )
