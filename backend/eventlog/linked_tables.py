"""Piu' tabelle di un gestionale lette come un solo log a oggetti: ordini, righe, fatture, pagamenti.

Un gestionale non esporta eventi: esporta tabelle che si richiamano con un codice, e le date stanno nelle
colonne. Il consulente dice che cos'e' una riga, quali colonne indicano altri oggetti e quali date sono
eventi (``LinkedTables``); qui le tabelle diventano un log OCEL, senza aggiungere legami o date.

Si conservano i file com'erano, insieme alle scelte (``packed``): il log si ricostruisce a ogni lettura e
cio' che non torna finisce nel report di qualita' come per ogni altro file.
"""

from __future__ import annotations

import io
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import datetime
from typing import Protocol

from pydantic import Field, ValidationError, model_validator

from backend.eventlog.codes import same_code
from backend.eventlog.formats import AttributeColumn, AttributeType, NumberFormat, Spec, known_zone, parse_number, parse_time
from backend.eventlog.ocel import (
    EPOCH,
    Broken,
    BrokenRule,
    Link,
    Ocel,
    OcelEvent,
    OcelObject,
    OcelValue,
    ValueType,
    as_text,
    object_ids,
)
from backend.workspace_services.evidence.canonical import SourceUnreadable

FORMAT = "linked-tables"
#: Il nome con cui il pacchetto si conserva. Non e' fra i formati che si caricano: lo scrive solo DeliR.
SUFFIX = ".zip"
MAX_TABLES = 20
#: L'attributo di ogni evento che dice da quale riga di quale file viene.
SOURCE = "Riga di origine"
#: Fra il codice e il numero di riga: «45/10».
_LINE = "/"
_CHOICES = "delir.json"
_ALWAYS = EPOCH.isoformat()
_VALUE_TYPES: dict[AttributeType, ValueType] = {"number": "float", "date": "time", "text": "string", "category": "string"}
#: Un nome che si legge nelle analisi e si salva: non vuoto, senza il carattere nullo.
_NAME = r"^[^\x00]*[^\x00\s][^\x00]*$"


class ReadTable(Protocol):
    @property
    def header(self) -> tuple[str, ...]: ...
    @property
    def rows(self) -> tuple[tuple[str, ...], ...]: ...
    def lines(self) -> Iterator[int]: ...


class TableLink(Spec):
    """Una colonna con il codice di un altro oggetto: l'ordine a cui la fattura si riferisce."""

    column: str = Field(min_length=1)
    # Il numero di riga, se l'altro oggetto si riconosce solo da due colonne: la riga 10 dell'ordine 45.
    line: str | None = Field(default=None, min_length=1)
    type: str = Field(max_length=64, pattern=_NAME)


class TableEvent(Spec):
    """Una colonna con una data: che cosa e' accaduto in quel momento, detto dal consulente o da un'altra colonna."""

    column: str = Field(min_length=1)
    activity: str | None = Field(default=None, max_length=200, pattern=_NAME)
    activity_column: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _one_name(self):
        if (self.activity is None) == (self.activity_column is None):
            raise ValueError("per ogni data indica il nome dell'attività o la colonna che lo contiene")
        return self


class TableChoices(Spec):
    file: str = Field(min_length=1, max_length=255)
    # Il foglio, se il file e' un Excel: ogni foglio e' una tabella sua.
    sheet: str | None = Field(default=None, min_length=1, max_length=255)
    # Che cos'e' una riga, e la colonna del suo codice. Senza, la riga racconta solo eventi di altri oggetti.
    type: str | None = Field(default=None, max_length=64, pattern=_NAME)
    id: str | None = Field(default=None, min_length=1)
    # Il numero di riga, se il codice da solo si ripete.
    line: str | None = Field(default=None, min_length=1)
    links: tuple[TableLink, ...] = Field(default=(), max_length=20)
    events: tuple[TableEvent, ...] = Field(default=(), max_length=50)
    resource: str | None = Field(default=None, min_length=1)
    attributes: tuple[AttributeColumn, ...] = Field(default=(), max_length=100)
    # Come ogni colonna scrive le date (alla strftime); senza, ISO 8601. Due gestionali, due formati.
    dates: dict[str, str | None] = Field(default={}, max_length=150)

    @model_validator(mode="after")
    def _about_something(self):
        if (self.type is None) != (self.id is None):
            raise ValueError(f"{self.name()}: indica sia l'oggetto sia la colonna del suo codice")
        if self.type is None and not self.links:
            raise ValueError(f"{self.name()}: indica almeno un oggetto a cui la riga si riferisce")
        if self.line is not None and (self.id is None or self.line == self.id):
            raise ValueError(f"{self.name()}: il numero di riga si aggiunge alla colonna del codice")
        if len({(link.column, link.line) for link in self.links}) < len(self.links):
            raise ValueError(f"{self.name()}: la stessa colonna è indicata due volte")
        if len({one.name for one in self.attributes} | {SOURCE}) <= len(self.attributes):
            raise ValueError(f"{self.name()}: due attributi hanno lo stesso nome")
        return self

    def name(self) -> str:
        """Il nome della tabella, diverso per ogni foglio dello stesso file."""
        return f"{self.file} · {self.sheet}" if self.sheet else self.file

    def columns(self) -> set[str]:
        named = {one.column for part in (self.links, self.events, self.attributes) for one in part}
        lines = (self.line, *(link.line for link in self.links))
        return named | {column for column in (self.id, self.resource, *lines, *(one.activity_column for one in self.events)) if column}


class LinkedTables(Spec):
    tables: tuple[TableChoices, ...] = Field(min_length=1, max_length=MAX_TABLES)
    timezone: str = "Europe/Rome"
    numbers: NumberFormat = NumberFormat()
    # «0012» e «12» sono lo stesso codice. Lo scrive ``packed``: un log conservato prima di questa regola non la dice,
    # e continua a rispondere com'era quando il consulente l'ha analizzato.
    codes_alike: bool = False

    @model_validator(mode="after")
    def _with_events(self):
        known_zone(self.timezone)
        names = [table.name() for table in self.tables]
        if len(set(names)) < len(names):
            raise ValueError("due tabelle hanno lo stesso nome di file")
        owners = [table.type for table in self.tables if table.type is not None]
        if repeated := sorted({name for name in owners if owners.count(name) > 1}):
            raise ValueError(f"due tabelle descrivono lo stesso oggetto: {', '.join(repeated)}")
        if not any(table.events for table in self.tables):
            raise ValueError("indica almeno una colonna con la data di un evento")
        return self

    def files(self) -> list[str]:
        """I file delle tabelle, una volta ciascuno: piu' fogli possono stare nello stesso."""
        return list(dict.fromkeys(table.file for table in self.tables))


class LinkedTablesError(SourceUnreadable):
    """Le scelte non corrispondono alle tabelle; il messaggio dice che cosa manca."""


def packed(files: Sequence[tuple[str, bytes]], choices: LinkedTables) -> bytes:
    """I file com'erano e le scelte, in un pacchetto uguale a parita' di contenuto, letto con le regole di oggi."""
    out = io.BytesIO()
    # Non compresso: dal peso del log dipende dove e con quali limiti si legge.
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        # `ZipInfo` senza data: lo stesso contenuto da' gli stessi byte, e ricaricarlo ritrova il suo log.
        archive.writestr(zipfile.ZipInfo(_CHOICES), choices.model_copy(update={"codes_alike": True}).model_dump_json())
        for position, (_, content) in enumerate(files):
            archive.writestr(zipfile.ZipInfo(_member(position)), content)
    return out.getvalue()


def _member(position: int) -> str:
    """Il nome del file nel pacchetto: quello vero sta nelle scelte."""
    return f"{position}.csv"


def unpacked(payload: bytes) -> tuple[LinkedTables, list[tuple[str, bytes]]]:
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            choices = LinkedTables.model_validate_json(archive.read(_CHOICES))
            return choices, [(name, archive.read(_member(position))) for position, name in enumerate(choices.files())]
    except (zipfile.BadZipFile, KeyError, ValidationError) as exc:
        raise LinkedTablesError("Le tabelle collegate non si leggono: caricale di nuovo.") from exc


def joined(tables: Mapping[str, ReadTable], choices: LinkedTables) -> tuple[Ocel, dict[BrokenRule, Broken]]:
    """Il log, e quante righe o celle non si sono potute leggere.

    Raises:
        LinkedTablesError: una tabella non ha le colonne indicate.
    """
    readers = [_Rows(table, tables[table.name()], choices) for table in choices.tables]
    owned = {table.type for table in choices.tables if table.type is not None}
    codes = _Codes(alike=choices.codes_alike)
    for rows in readers:
        for kind, code in rows.owned():
            codes.own(kind, code)
    named = object_ids((kind, codes.of(kind, code)) for rows in readers for kind, code in rows.mentioned())

    def name(kind: str, code: _Written) -> str:
        return named[kind, codes.of(kind, code)]

    log = Ocel()
    for rows in readers:
        rows.add_to(log, name)
    # Un codice citato da una colonna senza una sua tabella e' un oggetto di cui si sa solo il codice.
    for (kind, _), identity in named.items():
        if kind not in owned:
            log.object_types.setdefault(kind, {})
            log.objects.append(OcelObject(identity, kind, (), ()))
    broken: dict[BrokenRule, Broken] = defaultdict(Broken)
    if lost := _add_pairs(log, (pair for rows in readers for pair in rows.pairs(name))):
        broken["link_from_nowhere"].count = lost
    if early := _before_linked(log):
        broken["before_linked"].count = early
    for rows in readers:
        for rule, count in rows.unread.items():
            broken[rule].count += count
    return log, dict(broken)


#: Un codice com'e' scritto: una colonna, o due con il numero di riga.
_Written = tuple[str, ...]
#: L'identificativo di un oggetto, dato il tipo e il codice.
_Named = Callable[[str, _Written], str]


class _Codes:
    """Come si chiama ogni oggetto: lo stesso codice scritto in due modi (``same_code``) e' un oggetto solo.

    Vale la scrittura della tabella che lo descrive. Se quella tabella ne ha due che si somigliano, «0012» e «12»,
    sono due oggetti: allora conta solo la scrittura identica.
    """

    def __init__(self, *, alike: bool) -> None:
        self._same = same_code if alike else str
        self._owned: dict[tuple[str, _Written], list[_Written]] = defaultdict(list)
        self._known: dict[tuple[str, _Written], str] = {}

    def own(self, kind: str, code: _Written) -> None:
        if (kind, code) not in self._known:
            self._known[kind, code] = _LINE.join(code)
            self._owned[kind, self._reduced(code)].append(code)

    def of(self, kind: str, code: _Written) -> str:
        if (found := self._known.get((kind, code))) is None:
            alike = self._owned[kind, self._reduced(code)]
            if not alike:
                alike.append(code)
            found = self._known[kind, code] = _LINE.join(alike[0] if len(alike) == 1 else code)
        return found

    def _reduced(self, code: _Written) -> _Written:
        return tuple([self._same(part) for part in code])


def _before_linked(log: Ocel) -> int:
    """Quante righe finiscono prima che cominci l'oggetto che indicano: una fattura chiusa prima del suo ordine.

    Non prova che il legame sia sbagliato, e si tiene: di solito e' un codice riusato o una data scritta male.
    Si confrontano i giorni: una tabella puo' avere l'ora e l'altra no.
    """
    # Le date di una riga sono gli eventi che la riguardano come oggetto suo: il primo legame, senza ruolo.
    first: dict[str, datetime] = {}
    last: dict[str, datetime] = {}
    for event in log.events:
        if event.links and not event.links[0].role:
            own, when = event.links[0].target, datetime.fromisoformat(event.time)
            first[own] = min(when, first.get(own, when))
            last[own] = max(when, last.get(own, when))
    return sum(
        any(link.target in first and last[one.id].date() < first[link.target].date() for link in one.links if link.target != one.id)
        for one in log.objects if one.id in last
    )


def _add_pairs(log: Ocel, pairs: Iterable[tuple[str, Link]]) -> int:
    """I legami detti da una tabella di sole corrispondenze: ordine e prodotto sulla stessa riga. Quanti partono da un oggetto che non c'e'."""
    found: dict[str, dict[Link, None]] = defaultdict(dict)
    for source, link in pairs:
        found[source][link] = None
    if not found:
        return 0
    for position, one in enumerate(log.objects):
        if (links := found.pop(one.id, None)) is not None:
            log.objects[position] = one._replace(links=tuple(dict.fromkeys((*one.links, *links))))
    return sum(map(len, found.values()))


class _Rows:
    """Le righe di una tabella, lette con le scelte del consulente."""

    def __init__(self, choices: TableChoices, table: ReadTable, shared: LinkedTables) -> None:
        if missing := sorted(choices.columns() - set(table.header)):
            raise LinkedTablesError(f"{choices.name()}: colonne non presenti nel file: {', '.join(missing)}.")
        self._table = table
        self._choices = choices
        self._at = {name: position for position, name in enumerate(table.header)}
        self._zone = known_zone(shared.timezone)
        self._shared = shared
        self.unread: dict[BrokenRule, int] = defaultdict(int)

    def _code(self, row: tuple[str, ...], column: str, line: str | None) -> _Written | None:
        """Il codice, o ``None`` se la riga non lo dice tutto."""
        code = (row[self._at[column]],) if line is None else (row[self._at[column]], row[self._at[line]])
        return code if all(code) else None

    def _own(self, row: tuple[str, ...]) -> tuple[str, _Written] | None:
        kind, column = self._choices.type, self._choices.id
        if kind is None or column is None or (code := self._code(row, column, self._choices.line)) is None:
            return None
        return kind, code

    def _others(self, row: tuple[str, ...]) -> list[tuple[str, tuple[str, _Written]]]:
        return [
            (link.column, (link.type, code)) for link in self._choices.links
            if (code := self._code(row, link.column, link.line)) is not None
        ]

    def owned(self) -> Iterable[tuple[str, _Written]]:
        return (own for row in self._table.rows if (own := self._own(row)) is not None)

    def pairs(self, named: _Named) -> Iterator[tuple[str, Link]]:
        """Il primo oggetto di ogni riga con gli altri, se la tabella dice solo quali vanno insieme."""
        if self._choices.type is not None or self._choices.events or len(self._choices.links) < 2:
            return
        for row in self._table.rows:
            others = self._others(row)
            for column, other in others[1:]:
                yield named(*others[0][1]), Link(named(*other), column)

    def mentioned(self) -> Iterable[tuple[str, _Written]]:
        for row in self._table.rows:
            if (own := self._own(row)) is not None:
                yield own
            yield from (other for _, other in self._others(row))

    def add_to(self, log: Ocel, named: _Named) -> None:
        choices = self._choices
        kinds = {one.name: _VALUE_TYPES[one.type] for one in choices.attributes}
        if choices.type is not None:
            log.object_types.setdefault(choices.type, {}).update(kinds)
        for number, row in zip(self._table.lines(), self._table.rows, strict=True):
            own = self._own(row)
            if choices.type is not None and own is None:
                self.unread["row_without_id"] += 1
                continue
            links = tuple([Link(named(*other), column) for column, other in self._others(row)])
            values = tuple([
                (one.name, value) for one in choices.attributes if (value := self._value(row[self._at[one.column]], one))
            ])
            if own is not None:
                log.objects.append(OcelObject(
                    named(*own), own[0], tuple([OcelValue(name, _ALWAYS, value) for name, value in values]), links
                ))
                links = (Link(named(*own), ""), *links)
                values = ()
            self._add_events(log, number, row, links, values, kinds if own is None else {})

    def _add_events(
        self, log: Ocel, number: int, row: tuple[str, ...], links: tuple[Link, ...],
        values: tuple[tuple[str, str], ...], kinds: Mapping[str, ValueType],
    ) -> None:
        for position, event in enumerate(self._choices.events):
            # Una data vuota e' una cosa non ancora accaduta, non un errore.
            if not (written := row[self._at[event.column]]):
                continue
            activity = event.activity or row[self._at[event.activity_column or ""]]
            if not activity:
                self.unread["event_without_activity"] += 1
                continue
            when = parse_time(written, self._choices.dates.get(event.column), self._zone)
            if when is None:
                self.unread["event_without_date"] += 1
                continue
            found = {SOURCE: f"{self._choices.name()}, riga {number}", **dict(values)}
            types: dict[str, ValueType] = {SOURCE: "string", **kinds}
            if self._choices.resource and (person := row[self._at[self._choices.resource]]):
                found[self._choices.resource] = person
                types[self._choices.resource] = "string"
            log.event_types.setdefault(activity, {}).update(types)
            log.events.append(OcelEvent(f"{self._choices.name()}:{number}:{position}", activity, when.isoformat(), tuple(found.items()), links))

    def _value(self, raw: str, attribute: AttributeColumn) -> str:
        """Il valore scritto come vuole lo standard; vuoto se la cella non si legge."""
        if not raw or attribute.type not in ("number", "date"):
            return raw
        if attribute.type == "number":
            number = parse_number(raw, self._shared.numbers)
            if number is None:
                self.unread["unreadable_number"] += 1
                return ""
            return as_text(number)
        when = parse_time(raw, self._choices.dates.get(attribute.column), self._zone)
        if when is None:
            self.unread["unreadable_date"] += 1
            return ""
        return when.isoformat()
