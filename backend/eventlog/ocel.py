"""Un log a oggetti scritto nello standard OCEL 2.0: contenuto e regole, uguali per i tre formati.

La specifica (ocel-standard.org, versione 2.1 del documento) descrive JSON, XML e SQLite come tre
scritture dello stesso contenuto. ``ocel_reading`` le legge e ``ocel_writing`` le scrive; qui c'e' il
contenuto in mezzo, senza niente che dipenda dal formato.

I file veri non sempre rispettano lo standard. Cio' che impedisce di leggere si rifiuta; il resto si
legge e si conta (``Broken``): un legame verso un oggetto che non c'e' non sparisce in silenzio.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, NamedTuple, get_args

ValueType = Literal["string", "time", "integer", "float", "boolean"]
VALUE_TYPES: tuple[ValueType, ...] = get_args(ValueType)
#: Il momento zero dello standard: un valore scritto qui vale da sempre.
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

BrokenRule = Literal[
    "event_link_to_nowhere",
    "object_link_to_nowhere",
    "link_from_nowhere",
    "repeated_event_link",
    "repeated_object_link",
    "repeated_event_id",
    "repeated_object_id",
    "undeclared_type",
    "undeclared_attribute",
    # Solo nelle tabelle collegate: uno standard li esclude, un'esportazione no.
    "row_without_id",
    "event_without_activity",
    "event_without_date",
    "unreadable_date",
    "unreadable_number",
    "before_linked",
]
_SAMPLES = 5


class Link(NamedTuple):
    """Verso quale oggetto, e con quale ruolo."""

    target: str
    role: str


class OcelEvent(NamedTuple):
    id: str
    type: str
    #: ISO 8601 con il fuso, o il testo del file se non e' una data.
    time: str
    values: tuple[tuple[str, str], ...]
    links: tuple[Link, ...]


class OcelValue(NamedTuple):
    """Il valore di un attributo da un certo momento in poi; senza momento vale da sempre."""

    name: str
    since: str
    value: str


class OcelObject(NamedTuple):
    id: str
    type: str
    values: tuple[OcelValue, ...]
    links: tuple[Link, ...]


@dataclass(slots=True)
class Broken:
    """Quante volte il file non rispetta una regola, e in quali eventi succede per primi (1 = il primo)."""

    count: int = 0
    events: list[int] = field(default_factory=list)


@dataclass(slots=True)
class Ocel:
    #: Per ogni tipo dichiarato, i suoi attributi.
    event_types: dict[str, dict[str, ValueType]] = field(default_factory=dict)
    object_types: dict[str, dict[str, ValueType]] = field(default_factory=dict)
    events: list[OcelEvent] = field(default_factory=list)
    objects: list[OcelObject] = field(default_factory=list)
    #: Legami scritti per un evento o un oggetto che il file non ha: solo in SQLite stanno in una tabella a parte.
    orphans: int = 0


def checked(log: Ocel) -> tuple[Ocel, dict[BrokenRule, Broken]]:
    """Il log con i soli riferimenti che esistono, e quante volte il file non rispettava lo standard.

    Un tipo o un attributo usato e non dichiarato si dichiara, come testo. Di due eventi o due oggetti
    con lo stesso identificativo resta il primo: unirli vorrebbe dire scegliere quale dei due e' vero.
    """
    broken: dict[BrokenRule, Broken] = defaultdict(Broken)

    def add(rule: BrokenRule, event: int | None = None, times: int = 1) -> None:
        found = broken[rule]
        found.count += times
        if event is not None and len(found.events) < _SAMPLES:
            found.events.append(event)

    event_types = {name: dict(attributes) for name, attributes in log.event_types.items()}
    object_types = {name: dict(attributes) for name, attributes in log.object_types.items()}

    def declare(types: dict[str, dict[str, ValueType]], kind: str, names: list[str], event: int | None) -> None:
        if kind not in types:
            types[kind] = {}
            add("undeclared_type", event)
        for name in names:
            if name not in types[kind]:
                types[kind][name] = "string"
                add("undeclared_attribute", event)

    if log.orphans:
        add("link_from_nowhere", times=log.orphans)
    known: dict[str, OcelObject] = {}
    for one in log.objects:
        if one.id in known:
            add("repeated_object_id")
            continue
        known[one.id] = one
        declare(object_types, one.type, [value.name for value in one.values], None)

    def existing(links: tuple[Link, ...], nowhere: BrokenRule, repeated: BrokenRule, event: int | None) -> tuple[Link, ...]:
        found = [link for link in links if link.target in known]
        if len(found) < len(links):
            add(nowhere, event, len(links) - len(found))
        unique = tuple(dict.fromkeys(found))
        if len(unique) < len(found):
            add(repeated, event, len(found) - len(unique))
        return unique if len(unique) < len(links) else links

    def linked[Side: (OcelEvent, OcelObject)](one: Side, links: tuple[Link, ...]) -> Side:
        return one if links is one.links else one._replace(links=links)

    objects = [
        linked(one, existing(one.links, "object_link_to_nowhere", "repeated_object_link", None)) for one in known.values()
    ]
    events: list[OcelEvent] = []
    # La posizione e' quella nel log che resta: le analisi contano quelle righe.
    ids: dict[str, int] = {}
    for event in log.events:
        if event.id in ids:
            add("repeated_event_id", ids[event.id])
            continue
        position = ids[event.id] = len(events) + 1
        declare(event_types, event.type, [name for name, _ in event.values], position)
        events.append(linked(event, existing(event.links, "event_link_to_nowhere", "repeated_event_link", position)))
    return Ocel(event_types, object_types, events, objects), dict(broken)


def object_ids(found: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str]:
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


def moment(raw: str) -> datetime | None:
    """La data dello standard: ISO 8601, in UTC se non dice il fuso. ``None`` se non e' una data."""
    if not raw:
        return None
    try:
        found = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def plain_time(raw: str) -> str:
    """La stessa data scritta sempre allo stesso modo e con il fuso; il testo com'e' se non e' una data."""
    found = moment(raw)
    return raw if found is None else found.isoformat()


class History:
    """I valori degli attributi di ogni oggetto nel tempo."""

    def __init__(self, objects: list[OcelObject]) -> None:
        self._values: dict[str, dict[str, list[tuple[datetime, str]]]] = {}
        for one in objects:
            by_name: dict[str, list[tuple[datetime, str]]] = {}
            for value in one.values:
                by_name.setdefault(value.name, []).append((moment(value.since) or EPOCH, value.value))
            for changes in by_name.values():
                # A pari momento resta l'ordine del file, e vale l'ultimo scritto.
                changes.sort(key=lambda change: change[0])
            if by_name:
                self._values[one.id] = by_name

    def at(self, owner: str, name: str, when: datetime | None) -> str:
        """Il valore in quel momento, vuoto se il file non lo dice ancora; senza momento, l'ultimo."""
        changes = self._values.get(owner, {}).get(name)
        if not changes:
            return ""
        if when is None:
            return changes[-1][1]
        found = ""
        for since, value in changes:
            if since > when:
                break
            found = value
        return found

    def ever(self, owner: str, name: str) -> set[str]:
        """Tutti i valori scritti, senza i vuoti: un vuoto dice che lì non c'e' scritto niente, non un valore nuovo."""
        return {value.strip() for _, value in self._values.get(owner, {}).get(name, ())} - {""}

    def last(self, owner: str) -> dict[str, str]:
        return {name: changes[-1][1] for name, changes in self._values.get(owner, {}).items()}


def as_text(value: object) -> str:
    """Un valore come testo, uguale nei tre formati: ``true`` e non ``True``, niente per l'assenza."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str):
        return str(value)
    if value.isascii() and "\x00" not in value:
        return value
    # Il carattere nullo e i mezzi caratteri che JSON ammette non si salvano da nessuna parte.
    return value.replace("\x00", "").encode("utf-8", "replace").decode()


_TYPED: dict[ValueType, Callable[[str], object]] = {
    "integer": int,
    "float": float,
    "boolean": lambda text: {"true": True, "1": True, "false": False, "0": False}[text.lower()],
}


def typed(text: str, kind: ValueType) -> object:
    """Il testo nel tipo dichiarato; resta testo se il file dichiarava un tipo che il valore non ha."""
    read = _TYPED.get(kind)
    if read is None:
        return text
    try:
        found = read(text)
    except (ValueError, KeyError):
        return text
    # «nan» e «infinito» sono numeri per Python ma non per JSON.
    return found if not isinstance(found, float) or abs(found) < float("inf") else text


# --------------------------------------------------------------------------- #
# Dal lettore isolato all'app: valori JSON, a blocchi
# --------------------------------------------------------------------------- #

_PER_BLOCK = 500


def to_values(log: Ocel, broken: dict[BrokenRule, Broken]) -> Iterator[Any]:
    yield {
        "event_types": log.event_types, "object_types": log.object_types,
        "broken": {rule: [found.count, found.events] for rule, found in broken.items()},
    }
    for kind, items in (("objects", log.objects), ("events", log.events)):
        for start in range(0, len(items), _PER_BLOCK):
            yield [kind, items[start:start + _PER_BLOCK]]


def from_values(values: Iterator[Any]) -> tuple[Ocel, dict[BrokenRule, Broken]]:
    head = next(values)
    log = Ocel(head["event_types"], head["object_types"])
    # Lo stesso oggetto torna in migliaia di eventi: un solo testo per valore e un solo legame.
    known: dict[str, str] = {}
    links: dict[tuple[str, str], Link] = {}

    def text(value: str) -> str:
        return known.setdefault(value, value)

    def linked(found: list[list[str]]) -> tuple[Link, ...]:
        return tuple([links.setdefault((target, role), Link(text(target), text(role))) for target, role in found])

    for kind, block in values:
        if kind == "objects":
            log.objects += [
                OcelObject(text(i), text(type_), tuple([OcelValue(text(n), text(since), text(v)) for n, since, v in own]), linked(to))
                for i, type_, own, to in block
            ]
        else:
            log.events += [
                OcelEvent(i, text(type_), time, tuple([(text(n), text(v)) for n, v in own]), linked(to))
                for i, type_, time, own, to in block
            ]
    return log, {rule: Broken(count, events) for rule, (count, events) in head["broken"].items()}
