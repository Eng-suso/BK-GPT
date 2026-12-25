"""Lettura di OCEL 2.0 in JSON, XML e SQLite: tre scritture dello stesso log (``ocel.Ocel``).

Gira nel lettore isolato dei file caricati. Il file si scorre, non si tiene aperto intero come
oggetti: nella memoria restano solo gli eventi e gli oggetti gia' ridotti all'essenziale.
"""

from __future__ import annotations

import codecs
import json
import re
import shutil
import sqlite3
import tempfile
from collections import defaultdict
from collections.abc import Hashable, Iterable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree as SafeElementTree
from defusedxml.common import DefusedXmlException

from backend.eventlog.compact import Content, opened
from backend.eventlog.ocel import VALUE_TYPES, Link, Ocel, OcelEvent, OcelObject, OcelValue, ValueType, as_text, plain_time
from backend.workspace_services.evidence.canonical import SourceUnreadable

SUFFIXES = {
    ".json": "ocel-json", ".jsonocel": "ocel-json",
    ".xml": "ocel-xml", ".xmlocel": "ocel-xml",
    ".sqlite": "ocel-sqlite", ".sqlite3": "ocel-sqlite",
}


class OcelFileError(SourceUnreadable):
    """Il file non e' un log OCEL 2.0; il messaggio dice perche'."""


_NOT_OCEL = "Il file non è un log a oggetti OCEL 2.0: mancano {missing}."


def format_of(filename: str) -> str | None:
    """Il formato OCEL detto dal nome del file, o ``None`` se il file e' altro."""
    name = filename.lower()
    return next((found for suffix, found in SUFFIXES.items() if name.endswith(suffix)), None)


def read_ocel(filename: str, content: Content) -> Ocel:
    """
    Raises:
        OcelFileError: il file non e' leggibile, o non e' un log OCEL 2.0.
    """
    found = format_of(filename)
    if found == "ocel-json":
        return read_json(opened(content))
    if found == "ocel-xml":
        return read_xml(opened(content))
    if found == "ocel-sqlite":
        return read_sqlite(opened(content))
    raise OcelFileError("Formato non supportato: un log OCEL 2.0 è in JSON, XML o SQLite.")


def _value_type(raw: object) -> ValueType:
    """Il tipo dichiarato; quello che lo standard non prevede si legge come testo."""
    return next((kind for kind in VALUE_TYPES if kind == str(raw).lower()), "string")


class _Texts:
    """Tipi, attributi, ruoli e legami si ripetono su ogni evento: se ne tiene uno solo per valore."""

    def __init__(self) -> None:
        self._known: dict[Hashable, Any] = {}
        self._links: dict[Hashable, Any] = {}

    def __call__[Value: Hashable](self, value: Value) -> Value:
        return self._known.setdefault(value, value)

    def links[Value: Hashable](self, value: Value) -> Value:
        """Un legame, o tutti quelli di un evento. A parte: un ``Link`` e' uguale a un attributo con gli stessi due testi."""
        return self._links.setdefault(value, value)


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #

_CHUNK = 1024 * 1024
_SPACE = re.compile(r"[ \t\n\r]*")
_JSON_BROKEN = "Il file JSON non è valido o è incompleto."


class _JsonArrays:
    """Gli elenchi di primo livello di un documento JSON, un elemento alla volta.

    ``json.load`` terrebbe in memoria il file intero come dizionari, molte volte il suo peso.
    """

    def __init__(self, file: BinaryIO) -> None:
        #: I nomi di primo livello letti finora, anche con un elenco vuoto.
        self.names: set[str] = set()
        self._file = file
        self._decoder = json.JSONDecoder(parse_constant=_not_a_number)
        self._text = codecs.getincrementaldecoder("utf-8-sig")()
        self._buffer = ""
        self._at = 0
        self._ended = False

    def items(self) -> Iterator[tuple[str, Any]]:
        """Coppie (nome dell'elenco, elemento). I valori che non sono elenchi si saltano.

        Raises:
            OcelFileError: non e' un oggetto JSON, o si interrompe a meta'.
        """
        self._expect("{")
        if self._peek() == "}":
            return
        while True:
            name = self._value()
            if not isinstance(name, str):
                raise OcelFileError(_JSON_BROKEN)
            self.names.add(name)
            self._expect(":")
            if self._peek() == "[":
                self._expect("[")
                if self._peek() == "]":
                    self._expect("]")
                else:
                    while True:
                        yield name, self._value()
                        if self._expect(",]") == "]":
                            break
            else:
                self._value()
            if self._expect(",}") == "}":
                return

    def _peek(self) -> str:
        while True:
            found = _SPACE.match(self._buffer, self._at)
            self._at = found.end() if found else self._at
            if self._at < len(self._buffer):
                return self._buffer[self._at]
            if not self._more(_CHUNK):
                raise OcelFileError(_JSON_BROKEN)

    def _expect(self, wanted: str) -> str:
        found = self._peek()
        if found not in wanted:
            raise OcelFileError(_JSON_BROKEN)
        self._at += 1
        return found

    def _value(self) -> Any:
        self._peek()
        wanted = _CHUNK
        while True:
            try:
                value, end = self._decoder.raw_decode(self._buffer, self._at)
            except json.JSONDecodeError:
                end = -1
            except RecursionError as exc:
                raise OcelFileError(_JSON_BROKEN) from exc
            # Un numero in fondo al pezzo letto puo' continuare nel prossimo.
            if 0 <= end < len(self._buffer) or (end >= 0 and self._ended):
                self._at = end
                return value
            # Il doppio ogni volta: un elemento lunghissimo non si rilegge da capo a ogni pezzo.
            if not self._more(wanted):
                raise OcelFileError(_JSON_BROKEN)
            wanted *= 2

    def _more(self, size: int) -> bool:
        if self._ended:
            return False
        chunk = self._file.read(size)
        self._ended = not chunk
        try:
            text = self._text.decode(chunk, final=self._ended)
        except UnicodeDecodeError as exc:
            raise OcelFileError("Il file JSON non è in UTF-8, come chiede lo standard.") from exc
        self._buffer = self._buffer[self._at:] + text
        self._at = 0
        # A file finito un ultimo giro: ora si sa che il valore in fondo e' completo.
        return True


def _not_a_number(_: str) -> None:
    """``NaN`` e ``Infinity`` non sono JSON, ma alcune librerie li scrivono: valore assente."""


def read_json(file: BinaryIO) -> Ocel:
    log, text, arrays = Ocel(), _Texts(), _JsonArrays(file)
    try:
        for name, one in arrays.items():
            if name == "events":
                log.events.append(_json_event(one, text))
            elif name == "objects":
                log.objects.append(_json_object(one, text))
            elif name in ("eventTypes", "objectTypes"):
                types = log.event_types if name == "eventTypes" else log.object_types
                types[_required(one, "name")] = {
                    _required(item, "name"): _value_type(item.get("type")) for item in _list(one, "attributes")
                }
    except (AttributeError, TypeError) as exc:
        # Un testo dove lo standard vuole un oggetto, o viceversa.
        raise OcelFileError("Il file JSON non ha la struttura di OCEL 2.0.") from exc
    except ValueError as exc:
        if isinstance(exc, OcelFileError):
            raise
        raise OcelFileError(_JSON_BROKEN) from exc
    return _complete(log, {"events": "gli eventi", "objects": "gli oggetti"}, arrays.names)


def _complete(log: Ocel, needed: dict[str, str], seen: set[str]) -> Ocel:
    missing = [said for name, said in needed.items() if name not in seen]
    if missing:
        raise OcelFileError(_NOT_OCEL.format(missing=" e ".join(missing)))
    if not log.events:
        raise OcelFileError("Il file non contiene eventi.")
    return log


def _list(one: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return one.get(name) or []


def _required(one: dict[str, Any], name: str) -> str:
    value = as_text(one.get(name))
    if not value:
        raise OcelFileError(f"Un elemento del file non ha «{name}», che lo standard OCEL 2.0 richiede.")
    return value


def _json_event(one: dict[str, Any], text: _Texts) -> OcelEvent:
    return OcelEvent(
        _required(one, "id"), text(_required(one, "type")), plain_time(as_text(one.get("time"))),
        text(tuple([
            text((text(_required(item, "name")), text(as_text(item.get("value"))))) for item in _list(one, "attributes")
        ])),
        _json_links(one, text),
    )


def _json_object(one: dict[str, Any], text: _Texts) -> OcelObject:
    return OcelObject(
        _required(one, "id"), text(_required(one, "type")),
        tuple([
            OcelValue(text(_required(item, "name")), text(plain_time(as_text(item.get("time")))), text(as_text(item.get("value"))))
            for item in _list(one, "attributes")
        ]),
        _json_links(one, text),
    )


def _json_links(one: dict[str, Any], text: _Texts) -> tuple[Link, ...]:
    return text.links(tuple([
        text.links(Link(text(_required(item, "objectId")), text(as_text(item.get("qualifier"))))) for item in _list(one, "relationships")
    ]))


# --------------------------------------------------------------------------- #
# XML
# --------------------------------------------------------------------------- #


def read_xml(file: BinaryIO) -> Ocel:
    log, text = Ocel(), _Texts()
    seen: set[str] = set()
    # Dove siamo: «events» e «objects» sono anche nomi di elenchi dentro un evento.
    path: list[str] = []
    root: Element | None = None
    try:
        for step, element in SafeElementTree.iterparse(file, events=("start", "end")):
            tag = _local(element.tag)
            if step == "start":
                path.append(tag)
                if root is None:
                    root = element
                    if tag != "log":
                        raise OcelFileError(_NOT_OCEL.format(missing="gli eventi e gli oggetti"))
                elif len(path) == 2:
                    seen.add(tag)
                continue
            path.pop()
            if len(path) != 2:
                continue
            place = path[1]
            if place == "events" and tag == "event":
                log.events.append(_xml_event(element, text))
            elif place == "objects" and tag == "object":
                log.objects.append(_xml_object(element, text))
            elif (place, tag) in (("event-types", "event-type"), ("object-types", "object-type")):
                types = log.event_types if tag == "event-type" else log.object_types
                types[_xml_required(element, "name")] = {
                    _xml_required(item, "name"): _value_type(item.get("type")) for item in _children(element, "attributes")
                }
            # Quello che e' gia' stato letto si libera: il contenitore terrebbe tutto il file.
            element.clear()
            assert root is not None
            root[-1].clear()
    except DefusedXmlException as exc:
        raise OcelFileError("Il file XML contiene costrutti non ammessi (entità o DTD).") from exc
    except ParseError as exc:
        raise OcelFileError("Il file XML non è valido.") from exc
    return _complete(log, {"events": "gli eventi", "objects": "gli oggetti"}, seen)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(element: Element, group: str) -> Iterator[Element]:
    for child in element:
        if _local(child.tag) == group:
            yield from child


def _xml_required(element: Element, name: str) -> str:
    value = element.get(name)
    if not value:
        raise OcelFileError(f"Un elemento del file non ha «{name}», che lo standard OCEL 2.0 richiede.")
    return value


def _xml_event(element: Element, text: _Texts) -> OcelEvent:
    return OcelEvent(
        _xml_required(element, "id"), text(_xml_required(element, "type")), plain_time(element.get("time", "")),
        text(tuple([
            text((text(_xml_required(item, "name")), text(item.text or ""))) for item in _children(element, "attributes")
        ])),
        _xml_links(element, text),
    )


def _xml_object(element: Element, text: _Texts) -> OcelObject:
    return OcelObject(
        _xml_required(element, "id"), text(_xml_required(element, "type")),
        tuple([
            OcelValue(text(_xml_required(item, "name")), text(plain_time(item.get("time", ""))), text(item.text or ""))
            for item in _children(element, "attributes")
        ]),
        _xml_links(element, text),
    )


def _xml_links(element: Element, text: _Texts) -> tuple[Link, ...]:
    # La specifica scrive il ruolo in «qualifier», l'esempio del sito in «relationship».
    return text.links(tuple([
        text.links(Link(text(_xml_required(item, "object-id")), text(item.get("qualifier") or item.get("relationship") or "")))
        for item in _children(element, "objects")
    ]))


# --------------------------------------------------------------------------- #
# SQLite
# --------------------------------------------------------------------------- #

_SQLITE_START = b"SQLite format 3\x00"
_SQLITE_BROKEN = "Il file SQLite è danneggiato o non è un database SQLite."
_TABLES = ("event", "object", "event_object", "object_object", "event_map_type", "object_map_type")
_SQL_TYPES: tuple[tuple[str, ValueType], ...] = (
    # Nell'ordine in cui si provano: «TIMESTAMP» contiene «INT» solo per caso, ma «DATETIME» no.
    ("BOOL", "boolean"), ("TIME", "time"), ("DATE", "time"), ("INT", "integer"),
    ("REAL", "float"), ("FLOA", "float"), ("DOUB", "float"), ("NUMERIC", "float"), ("DECIMAL", "float"),
)


def read_sqlite(file: BinaryIO) -> Ocel:
    """Dal disco, una pagina alla volta: in memoria il database intero peserebbe due volte il file."""
    # Zero byte per SQLite sono un database vuoto.
    if file.read(len(_SQLITE_START)) != _SQLITE_START:
        raise OcelFileError(_SQLITE_BROKEN)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "log.sqlite"
        with path.open("wb") as copy:
            copy.write(_SQLITE_START)
            shutil.copyfileobj(file, copy, _CHUNK)
        try:
            # `immutable`: niente blocchi e niente giornale da recuperare accanto al file.
            with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)) as base:
                return _read_tables(base)
        # MemoryError passa: lo riconosce chi ha messo il limite.
        except (sqlite3.Error, UnicodeDecodeError) as exc:
            raise OcelFileError(_SQLITE_BROKEN) from exc


def _read_tables(base: sqlite3.Connection) -> Ocel:
    # Il database arriva da fuori: niente funzioni o viste scelte da chi lo ha scritto, solo lettura di tabelle.
    base.execute("PRAGMA trusted_schema = OFF")
    base.execute("PRAGMA query_only = ON")
    base.execute("PRAGMA cell_size_check = ON")
    base.text_factory = lambda raw: raw.decode("utf-8", "replace")
    tables = {
        name for name, sql in base.execute("SELECT name, sql FROM sqlite_schema WHERE type = 'table'")
        # Una tabella virtuale esegue il codice di un'estensione.
        if not re.match(r"\s*CREATE\s+VIRTUAL", sql or "", re.IGNORECASE)
    }
    missing = [name for name in _TABLES if name not in tables]
    if missing:
        raise OcelFileError(_NOT_OCEL.format(missing="le tabelle " + ", ".join(missing)))
    log, text = Ocel(), _Texts()

    event_rows: dict[str, tuple[str, tuple[tuple[str, str], ...]]] = {}
    for kind, table in _types(base, "event", tables):
        columns = _own_columns(base, table)
        log.event_types[kind] = dict(columns)
        for identity, time, *values in _rows(base, table, ["ocel_id", "ocel_time", *(name for name, _ in columns)]):
            event_rows.setdefault(as_text(identity), (plain_time(as_text(time)), text(tuple([
                text((text(name), text(_said_by(value, declared))))
                for (name, declared), value in zip(columns, values, strict=True) if value is not None
            ]))))
    changes: dict[str, list[OcelValue]] = defaultdict(list)
    for kind, table in _types(base, "object", tables):
        columns = _own_columns(base, table)
        log.object_types[kind] = dict(columns)
        # Un tipo senza attributi non cambia mai: alcuni programmi non scrivono nemmeno la colonna.
        for identity, time, changed, *values in _rows(
            base, table, ["ocel_id", "ocel_time", "ocel_changed_field", *(name for name, _ in columns)]
        ) if columns else ():
            for (name, declared), value in zip(columns, values, strict=True):
                # Una riga di modifica riguarda solo la colonna che dice di cambiare.
                if value is not None and (not changed or changed == name):
                    changes[as_text(identity)].append(OcelValue(text(name), text(plain_time(as_text(time))), text(_said_by(value, declared))))

    touched = _links(base, "event_object", ("ocel_event_id", "ocel_object_id"), text)
    related = _links(base, "object_object", ("ocel_source_id", "ocel_target_id"), text)
    for identity, kind in _rows(base, "event", ["ocel_id", "ocel_type"]):
        time, own = event_rows.pop(as_text(identity), ("", ()))
        log.events.append(OcelEvent(as_text(identity), text(as_text(kind)), time, own, text.links(tuple(touched.pop(as_text(identity), ())))))
    for identity, kind in _rows(base, "object", ["ocel_id", "ocel_type"]):
        one = as_text(identity)
        log.objects.append(OcelObject(one, text(as_text(kind)), tuple(changes.get(one, ())), tuple(related.pop(one, ()))))
    log.orphans = sum(map(len, touched.values())) + sum(map(len, related.values()))
    return _complete(log, {}, set())


def _said_by(value: object, declared: ValueType) -> str:
    """SQLite non ha i booleani: li tiene come 1 e 0."""
    return as_text(bool(value) if declared == "boolean" and value in (0, 1) else value)


def _types(base: sqlite3.Connection, side: str, tables: set[str]) -> Iterable[tuple[str, str]]:
    """I tipi dichiarati e la tabella di ognuno."""
    found = [(as_text(kind), f"{side}_{as_text(place)}") for kind, place in _rows(base, f"{side}_map_type", ["ocel_type", "ocel_type_map"])]
    missing = sorted(table for _, table in found if table not in tables)
    if missing:
        raise OcelFileError(_NOT_OCEL.format(missing="le tabelle " + ", ".join(missing[:5])))
    return found


def _own_columns(base: sqlite3.Connection, table: str) -> list[tuple[str, ValueType]]:
    described = base.execute(f"PRAGMA table_info({_quoted(table)})").fetchall()
    return [
        (name, next((kind for mark, kind in _SQL_TYPES if mark in (declared or "").upper()), "string"))
        for _, name, declared, *_ in described if name not in ("ocel_id", "ocel_time", "ocel_changed_field")
    ]


def _rows(base: sqlite3.Connection, table: str, columns: list[str]) -> sqlite3.Cursor:
    present = {name for _, name, *_ in base.execute(f"PRAGMA table_info({_quoted(table)})")}
    missing = [name for name in columns if name not in present]
    if missing:
        # Fra virgolette doppie SQLite leggerebbe una colonna assente come il testo del suo nome.
        raise OcelFileError(_NOT_OCEL.format(missing=f"le colonne {', '.join(missing)} della tabella {table}"))
    return base.execute(f"SELECT {', '.join(map(_quoted, columns))} FROM {_quoted(table)}")  # noqa: S608 - nomi fra virgolette


def _links(base: sqlite3.Connection, table: str, sides: tuple[str, str], text: _Texts) -> dict[str, list[Link]]:
    found: dict[str, list[Link]] = defaultdict(list)
    for source, target, role in _rows(base, table, [*sides, "ocel_qualifier"]):
        found[as_text(source)].append(text.links(Link(text(as_text(target)), text(as_text(role)))))
    return found


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
