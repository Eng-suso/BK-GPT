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

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.coverage import cut_cases, outside_dates, outside_usual, usual_period
from backend.eventlog.model import AttributeValue, CanonicalEvent, EventLog
from backend.eventlog.readers import PROGRESS_ROWS, OnProgress, Table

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
    # Il secondo documento, quando un caso ne ha piu' d'uno: le fatture di un ordine.
    # Vuota sulle righe che sono del caso intero.
    document: str | None = None
    resource: str | None = None
    role: str | None = None
    cost: str | None = None
    case_attributes: tuple[AttributeColumn, ...] = ()
    event_attributes: tuple[AttributeColumn, ...] = ()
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
        if self.document in self.case_id or self.document in self.activity:
            raise ValueError("il documento collegato è una colonna diversa da quelle del caso e dell'attività")
        names = [a.name for a in self.case_attributes + self.event_attributes]
        duplicated = sorted({n for n in names if names.count(n) > 1})
        if duplicated:
            raise ValueError(f"attributi con lo stesso nome: {', '.join(duplicated)}")
        return self

    def structure(self) -> set[str]:
        """Le colonne che dicono quale caso, quale passo e quando: non descrivono il caso."""
        times = (self.start, self.enable, self.end, self.timestamp, self.lifecycle)
        return {*self.case_id, *self.activity, *(column for column in times if column)}

    def columns(self) -> set[str]:
        used = {*self.case_id, *self.activity}
        used |= {c for c in (self.start, self.enable, self.end, self.timestamp, self.lifecycle, self.document, self.resource, self.role, self.cost) if c}
        used |= {a.column for a in self.case_attributes + self.event_attributes}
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
}
_EXCLUDING: set[IssueCode] = {
    "missing_case_id", "missing_activity", "missing_timestamp", "unreadable_timestamp",
    "end_before_start", "duplicate_event", "merged_duplicate", "unpaired_start", "unknown_lifecycle",
    "dropped_outside_period", "dropped_cut",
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

    @property
    def rows_excluded(self) -> int:
        return sum(issue.count for issue in self.issues if issue.excludes_rows)


class _Issues:
    def __init__(self) -> None:
        self._by_code: dict[IssueCode, Issue] = {}

    def add(self, code: IssueCode, row: int) -> None:
        issue = self._by_code.setdefault(
            code, Issue(code=code, message=_MESSAGES[code], excludes_rows=code in _EXCLUDING)
        )
        issue.count += 1
        if len(issue.rows) < _SAMPLE_ROWS:
            issue.rows.append(row)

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


def apply_mapping(
    table: Table,
    mapping: ColumnMapping,
    *,
    source_name: str | None = None,
    on_progress: OnProgress | None = None,
) -> tuple[EventLog, QualityReport]:
    check_columns(mapping, table.header)
    index = {name: position for position, name in enumerate(table.header)}
    zone = ZoneInfo(mapping.timestamps.timezone)
    issues = _Issues()

    def cell(row: tuple[str, ...], column: str | None) -> str:
        return row[index[column]].strip() if column else ""

    def joined(row: tuple[str, ...], columns: tuple[str, ...]) -> str:
        parts = [cell(row, column) for column in columns]
        return mapping.joiner.join(parts) if all(parts) else ""

    # La stessa data scritta uguale torna su molte righe: si legge una volta.
    moments: dict[str, datetime | None] = {}

    def moment(value: str) -> datetime | None:
        if value not in moments:
            moments[value] = _parse_time(value, mapping.timestamps.pattern, zone)
        return moments[value]

    raw: list[tuple[int, CanonicalEvent, str | None]] = []  # (riga, evento, transizione)
    case_attributes: dict[str, dict[str, AttributeValue]] = defaultdict(dict)
    seen: set[tuple[str, ...]] = set()
    identical: set[int] = set()

    for position, row in enumerate(table.rows):
        line = position + 2  # 1 = intestazione
        if on_progress is not None and position % PROGRESS_ROWS == 0:
            on_progress(position / len(table.rows))
        case_id = joined(row, mapping.case_id)
        activity = joined(row, mapping.activity)
        if not case_id:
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
        if row in seen:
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
        for name, value in _attributes(row, mapping.case_attributes, cell, mapping, zone, issues, line).items():
            known = case_attributes[case_id]
            if name in known and known[name] != value:
                issues.add("case_attribute_conflict", line)
            else:
                known.setdefault(name, value)

        raw.append((
            line,
            CanonicalEvent(
                case_id=case_id,
                activity=activity,
                end=when,
                start=start,
                enabled=enabled,
                resource=cell(row, mapping.resource) or None,
                role=cell(row, mapping.role) or None,
                cost=cost,
                attributes=attributes,
                document=cell(row, mapping.document) or None,
                source_row=line,
            ),
            transition,
        ))

    events = _pair_transitions(raw, issues) if mapping.lifecycle else [event for _, event, _ in raw]
    events = _repeated_events(events, issues, merge=mapping.merge_repeated, identical=identical)
    events, usual = _covered_events(events, mapping, zone, issues)
    kept = {event.case_id for event in events}
    log = EventLog(
        origin="real",
        events=tuple(events),
        case_attributes={case: dict(values) for case, values in case_attributes.items() if case in kept},
        source_name=source_name,
    )
    return log, _report(table, log, issues, usual)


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


def _pair_transitions(raw: list[tuple[int, CanonicalEvent, str | None]], issues: _Issues) -> list[CanonicalEvent]:
    """Ricompone start/complete per caso, attivita' e documento, nell'ordine del tempo."""
    open_starts: dict[tuple[str, str, str | None], list[tuple[int, CanonicalEvent]]] = defaultdict(list)
    events: list[CanonicalEvent] = []
    for line, event, transition in sorted(raw, key=lambda item: (item[1].end, item[0])):
        key = (event.case_id, event.activity, event.document)
        if transition == "start":
            open_starts[key].append((line, event))
            continue
        if open_starts[key]:
            _, started = open_starts[key].pop(0)
            events.append(_with_start(event, started.end, merge=started))
        else:
            events.append(event)
    for pending in open_starts.values():
        for line, _ in pending:
            issues.add("unpaired_start", line)
    return events


def _with_start(event: CanonicalEvent, start: datetime, *, merge: CanonicalEvent) -> CanonicalEvent:
    return CanonicalEvent(
        case_id=event.case_id,
        activity=event.activity,
        end=event.end,
        start=start,
        enabled=event.enabled or merge.enabled,
        resource=event.resource or merge.resource,
        role=event.role or merge.role,
        cost=event.cost if event.cost is not None else merge.cost,
        attributes={**merge.attributes, **event.attributes},
        document=event.document,
        source_row=event.source_row,
    )


def _repeated_events(events: list[CanonicalEvent], issues: _Issues, *, merge: bool, identical: set[int]) -> list[CanonicalEvent]:
    """Gli eventi che si distinguono solo per gli altri dati della riga: segnalati, o uniti se ``merge``.

    ``identical`` sono le righe uguali in tutto che il consulente ha tenuto: sono gia' segnalate.
    """
    seen: set[tuple] = set()
    kept: list[CanonicalEvent] = []
    for event in events:
        key = (event.case_id, event.activity, event.start, event.end, event.resource, event.document)
        if key in seen:
            if merge:
                issues.add("merged_duplicate", event.source_row or 0)
                continue
            if event.source_row not in identical:
                issues.add("possible_duplicate", event.source_row or 0)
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
