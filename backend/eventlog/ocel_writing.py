"""Scrittura di un log a oggetti in OCEL 2.0: JSON, XML e SQLite, dallo stesso contenuto (``ocel.Ocel``).

Un log arrivato in OCEL esce com'era, senza i riferimenti che non tornano. Uno arrivato come tabella
diventa a oggetti con cio' che il consulente ha indicato (``from_table``): nessun legame fra oggetti,
perche' la tabella non ne dichiara.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from datetime import datetime
from typing import Any, Literal
from xml.sax.saxutils import escape, quoteattr

from backend.eventlog.export import Exported
from backend.eventlog.mapping import AttributeType, ColumnMapping
from backend.eventlog.model import EventLog
from backend.eventlog.ocel import EPOCH, Link, Ocel, OcelEvent, OcelObject, OcelValue, ValueType, as_text, typed
from backend.eventlog.readers import Table

OcelFormat = Literal["json", "xml", "sqlite"]
_ALWAYS = EPOCH.isoformat()
_TYPES: dict[AttributeType, ValueType] = {"number": "float", "date": "time", "text": "string", "category": "string"}


# --------------------------------------------------------------------------- #
# Da una tabella
# --------------------------------------------------------------------------- #


def from_table(log: EventLog, table: Table, mapping: ColumnMapping) -> Ocel:
    """Gli eventi rimasti dopo le scelte del consulente, con il caso e gli altri oggetti che ha indicato."""
    others = [(item.name, table.header.index(item.column)) for item in mapping.objects]
    touched = {
        event.source_row: [(mapping.case_type(), event.case_id), *((name, code) for name, at in others if (code := table.cell(event, at)))]
        for event in log.events
    }
    named = _object_ids(one for found in touched.values() for one in found)
    own: dict[str, ValueType] = {item.name: _TYPES[item.type] for item in mapping.event_attributes}
    ours: dict[str, ValueType] = {"start": "time", "enabled": "time", "resource": "string", "role": "string", "cost": "float"}
    # Un attributo del consulente con lo stesso nome di uno nostro resta suo.
    names = {name: name if name not in own else f"{name} (DeliR)" for name in ours}
    kinds = {**{names[name]: kind for name, kind in ours.items()}, **own}
    events = []
    event_types: dict[str, dict[str, ValueType]] = {}
    for event in log.events:
        values: dict[str, object] = {
            **event.attributes,
            **{names[name]: getattr(event, name) for name in ours},
        }
        written = tuple([(name, _written(value)) for name, value in values.items() if value is not None])
        types = event_types.setdefault(event.activity, {})
        for name, _ in written:
            types[name] = kinds[name]
        events.append(OcelEvent(
            f"e{event.source_row}", event.activity, _written(event.end), written,
            tuple([Link(named[one], "") for one in touched[event.source_row]]),
        ))
    case_values = {item.name: _TYPES[item.type] for item in mapping.case_attributes}
    objects = [
        OcelObject(identity, kind, tuple([
            OcelValue(name, _ALWAYS, _written(value)) for name, value in log.case_attributes.get(code, {}).items()
        ]) if kind == mapping.case_type() else (), ())
        for (kind, code), identity in named.items()
    ]
    object_types: dict[str, dict[str, ValueType]] = {mapping.case_type(): case_values, **{name: {} for name, _ in others}}
    return Ocel(event_types, object_types, events, objects)


def _object_ids(found: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """Nello standard un codice indica un oggetto solo: se due tipi hanno lo stesso, il tipo entra nel codice."""
    owners: dict[str, dict[str, None]] = defaultdict(dict)
    for kind, code in found:
        owners[code][kind] = None
    named: dict[tuple[str, str], str] = {}
    taken = {code for code, kinds in owners.items() if len(kinds) == 1}
    for code, kinds in owners.items():
        for kind in kinds:
            identity = code if len(kinds) == 1 else f"{kind}:{code}"
            while len(kinds) > 1 and identity in taken:
                identity += "'"
            taken.add(identity)
            named[kind, code] = identity
    return named


def _written(value: object) -> str:
    return value.isoformat() if isinstance(value, datetime) else as_text(value)


# --------------------------------------------------------------------------- #
# I tre formati
# --------------------------------------------------------------------------- #


def write(log: Ocel, format: OcelFormat) -> Exported:
    content = _WRITERS[format](log)
    media_type, extension = _FILES[format]
    return Exported(content, media_type, extension, hashlib.sha256(content).hexdigest())


_FILES: dict[OcelFormat, tuple[str, str]] = {
    "json": ("application/json", "json"),
    "xml": ("application/xml; charset=utf-8", "xml"),
    "sqlite": ("application/vnd.sqlite3", "sqlite"),
}


def _json(log: Ocel) -> bytes:
    out = io.BytesIO()

    def items(name: str, found: Iterable[dict[str, Any]], end: str) -> None:
        # Un elemento per riga: scritto cosi' il file si apre anche con un editor.
        out.write(f'"{name}": ['.encode())
        for number, one in enumerate(found):
            out.write((",\n" if number else "\n").encode() + json.dumps(one, ensure_ascii=False).encode())
        out.write(("\n]" + end).encode())

    def typed_values(types: dict[str, dict[str, ValueType]], kind: str, name: str, value: str) -> object:
        return typed(value, types[kind][name])

    out.write(b"{")
    for name, types in (("objectTypes", log.object_types), ("eventTypes", log.event_types)):
        items(name, (
            {"name": kind, "attributes": [{"name": a, "type": t} for a, t in attributes.items()]} for kind, attributes in types.items()
        ), ",\n")
    items("objects", ({
        "id": one.id, "type": one.type,
        "attributes": [
            {"name": v.name, "time": v.since or _ALWAYS, "value": typed_values(log.object_types, one.type, v.name, v.value)}
            for v in one.values
        ],
        "relationships": _json_links(one.links),
    } for one in log.objects), ",\n")
    items("events", ({
        "id": one.id, "type": one.type, "time": one.time,
        "attributes": [{"name": n, "value": typed_values(log.event_types, one.type, n, v)} for n, v in one.values],
        "relationships": _json_links(one.links),
    } for one in log.events), "}\n")
    return out.getvalue()


def _json_links(links: tuple[Link, ...]) -> list[dict[str, str]]:
    return [{"objectId": link.target, "qualifier": link.role} for link in links]


#: I caratteri che XML 1.0 non puo' contenere, neanche scritti come codice.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _xml(log: Ocel) -> bytes:
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\n")
    out.writelines(line + "\n" for line in _xml_lines(log))
    out.flush()
    return out.buffer.getvalue()  # type: ignore[attr-defined]  # il BytesIO qui sopra


def _xml_lines(log: Ocel) -> Iterator[str]:
    yield '<?xml version="1.0" encoding="UTF-8"?>'
    yield "<log>"
    for side, types in (("object", log.object_types), ("event", log.event_types)):
        yield f"  <{side}-types>"
        for kind, attributes in types.items():
            yield f"    <{side}-type name={_attr(kind)}>"
            yield "      <attributes>"
            yield from (f"        <attribute name={_attr(name)} type={_attr(type_)}/>" for name, type_ in attributes.items())
            yield "      </attributes>"
            yield f"    </{side}-type>"
        yield f"  </{side}-types>"
    yield "  <objects>"
    for one in log.objects:
        yield f"    <object id={_attr(one.id)} type={_attr(one.type)}>"
        yield from _xml_inside("object", (
            f"<attribute name={_attr(v.name)} time={_attr(v.since or _ALWAYS)}>{_text(v.value)}</attribute>" for v in one.values
        ), one.links)
    yield "  </objects>"
    yield "  <events>"
    for event in log.events:
        yield f"    <event id={_attr(event.id)} type={_attr(event.type)} time={_attr(event.time)}>"
        yield from _xml_inside("event", (f"<attribute name={_attr(n)}>{_text(v)}</attribute>" for n, v in event.values), event.links)
    yield "  </events>"
    yield "</log>"


def _xml_inside(side: str, attributes: Iterable[str], links: tuple[Link, ...]) -> Iterator[str]:
    yield "      <attributes>"
    yield from (f"        {line}" for line in attributes)
    yield "      </attributes>"
    yield "      <objects>"
    yield from (f"        <relationship object-id={_attr(link.target)} qualifier={_attr(link.role)}/>" for link in links)
    yield "      </objects>"
    yield f"    </{side}>"


def _attr(value: str) -> str:
    return quoteattr(_NOT_XML.sub("\ufffd", value))


def _text(value: str) -> str:
    return escape(_NOT_XML.sub("\ufffd", value), {"\r": "&#13;"})


_SQL: dict[ValueType, str] = {"string": "TEXT", "time": "TIMESTAMP", "integer": "INTEGER", "float": "REAL", "boolean": "BOOLEAN"}
#: SQLite tiene interi fino a 64 bit: oltre, resta il testo.
_LARGEST = 2**63 - 1


def _sqlite(log: Ocel) -> bytes:
    with closing(sqlite3.connect(":memory:")) as base:
        # Nell'ordine dei riferimenti; le chiavi esterne sono quelle della specifica.
        base.executescript("""
            CREATE TABLE event_map_type (ocel_type TEXT PRIMARY KEY, ocel_type_map TEXT NOT NULL UNIQUE);
            CREATE TABLE object_map_type (ocel_type TEXT PRIMARY KEY, ocel_type_map TEXT NOT NULL UNIQUE);
            CREATE TABLE event (ocel_id TEXT PRIMARY KEY, ocel_type TEXT NOT NULL REFERENCES event_map_type(ocel_type));
            CREATE TABLE object (ocel_id TEXT PRIMARY KEY, ocel_type TEXT NOT NULL REFERENCES object_map_type(ocel_type));
            CREATE TABLE event_object (
                ocel_event_id TEXT NOT NULL REFERENCES event(ocel_id), ocel_object_id TEXT NOT NULL REFERENCES object(ocel_id),
                ocel_qualifier TEXT NOT NULL, PRIMARY KEY (ocel_event_id, ocel_object_id, ocel_qualifier));
            CREATE TABLE object_object (
                ocel_source_id TEXT NOT NULL REFERENCES object(ocel_id), ocel_target_id TEXT NOT NULL REFERENCES object(ocel_id),
                ocel_qualifier TEXT NOT NULL, PRIMARY KEY (ocel_source_id, ocel_target_id, ocel_qualifier));
        """)
        event_places = _type_tables(base, "event", log.event_types, ("ocel_id TEXT PRIMARY KEY REFERENCES event(ocel_id)", "ocel_time TIMESTAMP NOT NULL"))
        object_places = _type_tables(base, "object", log.object_types, (
            "ocel_id TEXT NOT NULL REFERENCES object(ocel_id)", "ocel_time TIMESTAMP NOT NULL", "ocel_changed_field TEXT",
        ))
        base.executemany("INSERT INTO event VALUES (?, ?)", ((one.id, one.type) for one in log.events))
        base.executemany("INSERT INTO object VALUES (?, ?)", ((one.id, one.type) for one in log.objects))
        base.executemany("INSERT INTO event_object VALUES (?, ?, ?)", ((e.id, *link) for e in log.events for link in e.links))
        base.executemany("INSERT INTO object_object VALUES (?, ?, ?)", ((o.id, *link) for o in log.objects for link in o.links))
        for event in log.events:
            insert, columns = event_places[event.type]
            row: list[Any] = [event.id, event.time, *[None] * len(columns)]
            for name, value in event.values:
                at, kind = columns[name][:2]
                row[2 + at] = _stored(value, kind)
            base.execute(insert, row)
        for one in log.objects:
            insert, columns = object_places[one.type]
            first: list[Any] = [one.id, _ALWAYS, None, *[None] * len(columns)]
            changes = []
            for name, since, value in one.values:
                at, kind, column = columns[name]
                if since in ("", _ALWAYS) and first[3 + at] is None:
                    first[3 + at] = _stored(value, kind)
                    continue
                change: list[Any] = [one.id, since or _ALWAYS, column, *[None] * len(columns)]
                change[3 + at] = _stored(value, kind)
                changes.append(change)
            base.executemany(insert, [first, *changes])
        base.commit()
        return base.serialize()


def _type_tables(
    base: sqlite3.Connection, side: str, types: dict[str, dict[str, ValueType]], first: tuple[str, ...]
) -> dict[str, tuple[str, dict[str, tuple[int, ValueType, str]]]]:
    """Una tabella per tipo. Ritorna, per tipo, come inserire una riga e posto, tipo e nome di ogni colonna."""
    places = {}
    # `event_object` e `event_map_type` esistono gia': un tipo «object» prende un altro nome.
    taken = {"object", "map_type"}
    for kind, attributes in types.items():
        table = _unique(re.sub(r"\W+", "_", kind).strip("_") or "type", taken, "_{}")
        base.execute(f"INSERT INTO {side}_map_type VALUES (?, ?)", (kind, table))  # noqa: S608 - `side` e' nostro
        # SQLite non distingue maiuscole e minuscole nei nomi delle colonne; lo standard si'.
        used = {"ocel_id", "ocel_time", "ocel_changed_field"}
        columns = {
            name: (at, type_, _unique(name, used, " ({})")) for at, (name, type_) in enumerate(attributes.items())
        }
        written = [*first, *(f"{_quoted(column)} {_SQL[type_]}" for _, type_, column in columns.values())]
        base.execute(f"CREATE TABLE {_quoted(f'{side}_{table}')} ({', '.join(written)})")
        places[kind] = (
            f"INSERT INTO {_quoted(f'{side}_{table}')} VALUES ({', '.join('?' * len(written))})", columns,  # noqa: S608
        )
    return places


def _unique(name: str, taken: set[str], numbered: str) -> str:
    found, number = name, 2
    while found.lower() in taken:
        found, number = name + numbered.format(number), number + 1
    taken.add(found.lower())
    return found


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _stored(value: str, kind: ValueType) -> object:
    found = typed(value, kind)
    return value if isinstance(found, int) and abs(found) > _LARGEST else found


_WRITERS: dict[OcelFormat, Callable[[Ocel], bytes]] = {"json": _json, "xml": _xml, "sqlite": _sqlite}
