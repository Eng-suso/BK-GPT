"""Un log OCEL come tabella: una riga per evento, e accanto gli oggetti che ogni riga tocca.

I motori leggono colonne. Qui ogni tipo di oggetto diventa una colonna con i suoi codici, e ogni
attributo di un oggetto una colonna con il valore **in quel momento**. Un evento che tocca piu' oggetti
dello stesso tipo resta una riga sola: la cella li elenca tutti, e ``LinkedRows.own`` da' quello del
caso da cui si guarda.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from backend.eventlog.objects import EventObject, ObjectRef
from backend.eventlog.ocel import Broken, BrokenRule, History, Link, Ocel, moment
from backend.workspace_services.evidence.canonical import SourceUnreadable

ACTIVITY = "ocel:activity"
TIMESTAMP = "ocel:timestamp"
#: Fra due codici nella stessa cella.
JOINER = " | "
#: Un file con migliaia di tipi inventati non deve diventare una tabella che riempie la memoria.
MAX_COLUMNS = 300


@dataclass(frozen=True, slots=True)
class _Column:
    type: str
    #: L'attributo dell'oggetto; ``None`` per la colonna dei codici.
    attribute: str | None


@dataclass(frozen=True, slots=True)
class LinkedRows:
    #: Il log com'era nel file, senza i riferimenti che non tornano.
    source: Ocel
    broken: dict[BrokenRule, Broken]
    #: Gli oggetti di ogni riga.
    events: tuple[tuple[EventObject, ...], ...]
    refs: dict[str, ObjectRef]
    history: History
    columns: dict[int, _Column]
    #: Per ogni tipo dichiarato: quanti oggetti ha, e quanti eventi ne toccano almeno uno.
    counts: dict[str, tuple[int, int]]

    def own(self, index: int, position: int, case_id: str) -> str | None:
        """La cella dal punto di vista di quel caso; ``None`` se la colonna non parla del suo tipo di oggetto."""
        column = self.columns.get(position)
        case = self.refs.get(case_id)
        if column is None or case is None or case.type != column.type:
            return None
        if column.attribute is None:
            return case_id
        return self.history.at(case_id, column.attribute, moment(self.source.events[index].time)).strip()

    def ever(self, position: int, code: str) -> set[str] | None:
        """I valori che quell'oggetto ha avuto, anche fuori dai suoi eventi; ``None`` se la colonna non lo descrive."""
        column, owner = self.columns.get(position), self.refs.get(code)
        if column is None or column.attribute is None or owner is None or owner.type != column.type:
            return None
        return self.history.ever(code, column.attribute)

    def codes(self, index: int, position: int, case_id: str) -> tuple[str, ...] | None:
        """Gli oggetti elencati in quella cella, uno per uno; ``None`` se la colonna non elenca oggetti."""
        column = self.columns.get(position)
        if column is None or column.attribute is not None:
            return None
        if (own := self.own(index, position, case_id)) is not None:
            return (own,)
        return tuple(dict.fromkeys([one.object.id for one in self.events[index] if one.object.type == column.type]))

    def each(self, index: int, position: int) -> tuple[str, ...] | None:
        """Ogni oggetto della riga, o il suo attributo in quel momento, chiunque la guardi; ``None`` se la colonna non parla di oggetti."""
        column = self.columns.get(position)
        if column is None:
            return None
        found = dict.fromkeys(one.object.id for one in self.events[index] if one.object.type == column.type)
        if column.attribute is None:
            return tuple(found)
        when = moment(self.source.events[index].time)
        return tuple(self.history.at(code, column.attribute, when).strip() for code in found)

    def of_type(self, position: int) -> tuple[str, ...] | None:
        """Tutti gli oggetti della colonna; ``None`` se la colonna non elenca oggetti."""
        column = self.columns.get(position)
        if column is None or column.attribute is not None:
            return None
        return tuple([one.id for one in self.source.objects if one.type == column.type])

    def types(self) -> dict[str, int]:
        """I tipi di oggetto, ognuno con la sua colonna."""
        return {column.type: position for position, column in self.columns.items() if column.attribute is None}


def linked_rows(log: Ocel, broken: dict[BrokenRule, Broken]) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...], LinkedRows]:
    """L'intestazione, le righe e gli oggetti di ognuna.

    Raises:
        SourceUnreadable: il log ha troppi tipi e attributi per farne una tabella.
    """
    refs = {one.id: ObjectRef(one.type, one.id) for one in log.objects}
    history = History(log.objects)
    # I nomi dei tipi vengono prima: il punto di vista scelto dal consulente e' il nome della colonna.
    # Le colonne sono quelle dichiarate, anche se vuote: una parte del log ha le stesse del log intero.
    taken = {ACTIVITY, TIMESTAMP, *log.object_types}
    header = [ACTIVITY, TIMESTAMP]
    of_event: dict[str, int] = {}
    for name in dict.fromkeys(name for attributes in log.event_types.values() for name in attributes):
        of_event[name] = len(header)
        header.append(_free(name, taken))
    columns: dict[int, _Column] = {}
    for kind, attributes in log.object_types.items():
        columns[len(header)] = _Column(kind, None)
        header.append(kind)
        for name in attributes:
            columns[len(header)] = _Column(kind, name)
            header.append(_free(f"{kind} · {name}", taken))
    if len(header) > MAX_COLUMNS:
        raise SourceUnreadable(
            f"Il file ha {len(header)} fra tipi di oggetto e attributi, più dei {MAX_COLUMNS} che si possono leggere insieme."
        )

    known: dict[str, str] = {}
    touched: dict[tuple[Link, ...], tuple[EventObject, ...]] = {}
    roles: dict[Link, EventObject] = {}
    events: list[tuple[EventObject, ...]] = []
    rows: list[tuple[str, ...]] = []
    concerning: Counter[str] = Counter()
    for event in log.events:
        # Gli eventi con gli stessi oggetti condividono lo stesso riferimento: `object_log` li controlla una volta.
        concerned = touched.get(event.links)
        if concerned is None:
            concerned = touched[event.links] = tuple([
                roles.setdefault(link, EventObject(refs[link.target], link.role)) for link in event.links
            ])
        events.append(concerned)
        row = [event.type, event.time, *[""] * (len(header) - 2)]
        for name, value in event.values:
            row[of_event[name]] = value
        by_type: dict[str, dict[str, None]] = {}
        for ref, _ in concerned:
            by_type.setdefault(ref.type, {})[ref.id] = None
        concerning.update(by_type.keys())
        when: datetime | None = moment(event.time)
        for position, column in columns.items():
            ids = by_type.get(column.type)
            if not ids:
                continue
            if column.attribute is None:
                cell = JOINER.join(ids)
            else:
                # Anche i valori uguali restano tutti: tre articoli da 10 non costano 10.
                values = [history.at(i, column.attribute, when) for i in ids]
                cell = JOINER.join(values) if any(values) else ""
            row[position] = known.setdefault(cell, cell)
        rows.append(tuple(row))
    declared = Counter(one.type for one in log.objects)
    counts = {kind: (declared[kind], concerning[kind]) for kind in log.object_types}
    return tuple(header), tuple(rows), LinkedRows(log, broken, tuple(events), refs, history, columns, counts)


def _free(name: str, taken: set[str]) -> str:
    """Il nome, con un numero se nella tabella ce n'e' gia' una uguale."""
    found, number = name, 2
    while found in taken:
        found, number = f"{name} ({number})", number + 1
    taken.add(found)
    return found
