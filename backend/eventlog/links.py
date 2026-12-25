"""Due processi collegati dai dati: quali casi passano dall'uno all'altro, in che ordine, dopo quanto.

Due log della stessa azienda parlano degli stessi oggetti: il numero d'ordine degli acquisti
torna nel log del magazzino. Quel codice comune dice se una freccia fra due processi c'e'
davvero, e quanto si aspetta fra la fine dell'uno e l'inizio dell'altro.

Il codice si riconosce dai valori, non dal nome della colonna, e il consulente puo'
cambiarlo. Ogni caso di ognuno dei due log ha un esito solo, cosi' i conti tornano; un caso
che non trova l'altro si segnala solo se l'altro file copre quel periodo.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from backend.eventlog.comparisons import Spread, UnknownChoice, spread_of
from backend.eventlog.kpi import percentile
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import EventLog
from backend.eventlog.readers import Table

#: Meno codici in comune possono essere una coincidenza.
MIN_SHARED = 3
#: Quota di casi, di almeno uno dei due log, che il codice deve collegare.
MIN_COVERAGE = 0.1
#: Un codice indica pochi casi in almeno uno dei due log: «Milano» o «reparto 3» ne indicano tanti.
MAX_CASES_PER_CODE = 3.0
#: L'ordine e' chiaro se quasi tutti i codici vanno nello stesso verso.
CLEAR_SHARE = 0.8
#: Quota dei valori di una colonna che devono sembrare codici.
CODE_SHARE = 0.8
_SAMPLE = 1000
#: Poche date sbagliate non allungano il periodo che un file copre.
_EDGE = 0.001

_DATE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T].*)?")
_AMOUNT = re.compile(r"[-+]?[\d.,' ]*[.,]\d{1,3}")
#: «1», «27», «350»: quantita' e progressivi si ripetono in ogni file senza voler dire niente.
_SMALL_NUMBER = re.compile(r"[-+]?0*\d{1,4}")

Order = Literal["clear", "mixed", "none"]
Finding = Literal["after", "during", "before", "not_arrived", "no_origin"]
Columns = tuple[str, str]


@dataclass(frozen=True, slots=True)
class LogCodes:
    """Quello che serve di un log per collegarlo a un altro: quando inizia e finisce ogni caso, e i suoi codici."""

    cases: tuple[str, ...]
    starts: tuple[float, ...]
    ends: tuple[float, ...]
    #: Colonna -> codice -> posizioni dei casi che lo portano.
    columns: dict[str, dict[str, tuple[int, ...]]]
    #: Le colonne che non sembrano codici: valgono solo dove il consulente le ha scelte.
    only_if_chosen: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Side:
    """I casi di uno dei due log. ``linked + missing + outside + uncoded = cases``."""

    cases: int
    linked: int
    #: L'altro file copre quel periodo, ma il codice non c'e'.
    missing: int
    #: L'altro file non copre quel periodo: non si puo' sapere.
    outside: int
    #: Il caso non ha un codice.
    uncoded: int


@dataclass(frozen=True, slots=True)
class Link:
    """Il passaggio da un log (``first``) a un altro. ``after + during + before = received.linked``."""

    first_column: str
    second_column: str
    #: ``none``: nessun codice in comune (solo con colonne scelte). ``mixed``: nessuno dei due viene prima.
    order: Order
    codes: int
    sent: Side
    received: Side
    #: Casi del secondo iniziati a primo finito: solo per loro c'e' un'attesa.
    after: int
    during: int
    before: int
    #: Secondi dalla fine del primo all'inizio del secondo.
    wait: Spread | None


@dataclass(frozen=True, slots=True)
class LinkedCase:
    """Un caso che prova un esito: il codice e, dai due lati, il caso con il suo momento."""

    code: str | None
    first_case: str | None
    first_end: float | None
    second_case: str | None
    second_start: float | None


def read_codes(log: EventLog, table: Table, mapping: ColumnMapping, *, wanted: Sequence[str] = ()) -> LogCodes:
    """I codici dei casi: le colonne che sembrano codici, e quelle in ``wanted`` comunque.

    Raises:
        UnknownChoice: una colonna di ``wanted`` non c'e'.
    """
    for name in wanted:
        if name not in table.header:
            raise UnknownChoice(f"Il file non ha la colonna «{name}».")
    times = {mapping.start, mapping.end, mapping.enable, mapping.timestamp, mapping.lifecycle}
    skipped = times | {*mapping.activity, mapping.cost, mapping.resource}
    recognised = {
        name for position, name in enumerate(table.header)
        if name not in skipped and _looks_like_codes(table.column(position))
    }
    positions = {name: position for position, name in enumerate(table.header) if name in recognised or name in wanted}
    # Il numero di una fattura sta in un caso solo, e in un log grande sono milioni: il caso si scrive una volta sola
    # per tutti i suoi codici, e l'elenco nasce dal secondo caso in poi.
    found: dict[str, dict[str, tuple[int, ...]]] = {name: {} for name in positions}
    several: dict[str, dict[str, list[int]]] = {name: {} for name in positions}
    cases = log.cases()
    for index, events in enumerate(cases.values()):
        alone = (index,)
        for name, position in positions.items():
            for code in {_code(one) for event in events for one in table.codes(event, position)} - {""}:
                first = found[name].setdefault(code, alone)
                if first is not alone:
                    several[name].setdefault(code, [*first]).append(index)
    for name, codes in several.items():
        found[name].update((code, tuple(indexes)) for code, indexes in codes.items())
    return LogCodes(
        cases=tuple(cases),
        starts=tuple(min((e.start or e.end).timestamp() for e in events) for events in cases.values()),
        ends=tuple(max(e.end.timestamp() for e in events) for events in cases.values()),
        columns=found,
        only_if_chosen=frozenset(found) - recognised,
    )


def find_link(one: LogCodes, other: LogCodes, *, columns: Columns | None = None) -> tuple[Link, bool] | None:
    """Il passaggio fra due log e se va da ``other`` a ``one``; ``None`` se non hanno un codice comune.

    ``columns`` sono le colonne scelte dal consulente, nell'ordine dei due log.
    """
    chosen = _columns(one, other, columns)
    if chosen is None:
        return None
    joined = _join(one, other, chosen)
    return joined.link(), joined.swapped


def link_cases(one: LogCodes, other: LogCodes, *, columns: Columns | None, finding: Finding) -> list[LinkedCase]:
    """I casi con quell'esito: prima le attese piu' lunghe."""
    chosen = _columns(one, other, columns)
    return [] if chosen is None else _join(one, other, chosen).found(finding)


# --------------------------------------------------------------------------- #
# Il codice comune
# --------------------------------------------------------------------------- #


def _code(value: str) -> str:
    """Lo stesso codice scritto in due modi: maiuscole, spazi e zeri davanti (Excel li toglie) non contano."""
    text = " ".join(value.split()).casefold()
    text = text.lstrip("0") or text
    return value if text == value else text


def _looks_like_codes(values: Iterable[str]) -> bool:
    sample: list[str] = []
    for value in values:
        if text := value.strip():
            sample.append(text)
            if len(sample) == _SAMPLE:
                break
    return bool(sample) and sum(map(_is_code, sample)) >= len(sample) * CODE_SHARE


def _is_code(text: str) -> bool:
    return (
        len(text) <= 64 and any(char.isdigit() for char in text)
        and not any(kind.fullmatch(text) for kind in (_DATE, _AMOUNT, _SMALL_NUMBER))
    )


def _columns(one: LogCodes, other: LogCodes, chosen: Columns | None) -> Columns | None:
    if not one.cases or not other.cases:
        return None
    return chosen or _common_columns(one, other)


def _common_columns(one: LogCodes, other: LogCodes) -> Columns | None:
    """La coppia di colonne che parla degli stessi oggetti, la piu' precisa fra quelle che collegano tanti casi."""
    candidates: list[tuple[float, float, bool, Columns]] = []
    for name, codes in one.columns.items():
        for other_name, other_codes in other.columns.items():
            if name in one.only_if_chosen or other_name in other.only_if_chosen:
                continue
            shared = codes.keys() & other_codes.keys()
            if len(shared) < MIN_SHARED:
                continue
            here = sum(len(codes[code]) for code in shared) / len(shared)
            there = sum(len(other_codes[code]) for code in shared) / len(shared)
            coverage = max(
                len({i for code in shared for i in codes[code]}) / len(one.cases),
                len({i for code in shared for i in other_codes[code]}) / len(other.cases),
            )
            if min(here, there) > MAX_CASES_PER_CODE or coverage < MIN_COVERAGE:
                continue
            same_name = _code(name) == _code(other_name)
            candidates.append((coverage, round(here + there, 1), not same_name, (name, other_name)))
    if not candidates:
        return None
    # Il fornitore copre tutti i casi, l'ordine quasi tutti: dei due e' l'ordine che dice quale va con quale.
    enough = max(coverage for coverage, *_ in candidates) / 2
    return min(
        (item for item in candidates if item[0] >= enough), key=lambda item: (item[1], item[2], -item[0], item[3])
    )[3]


# --------------------------------------------------------------------------- #
# I casi uno accanto all'altro
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Arrival:
    """Un caso del secondo log e quello del primo da cui dipende."""

    second: int
    first: int
    finding: Literal["after", "during", "before"]


@dataclass(frozen=True, slots=True)
class _Joined:
    first: LogCodes
    second: LogCodes
    columns: Columns
    swapped: bool
    order: Order
    shared: frozenset[str]
    arrivals: tuple[_Arrival, ...]
    not_arrived: tuple[int, ...]
    no_origin: tuple[int, ...]
    sent: Side
    received: Side

    def waits(self) -> Iterator[float]:
        for item in self.arrivals:
            if item.finding == "after":
                yield self.second.starts[item.second] - self.first.ends[item.first]

    def link(self) -> Link:
        count = {name: sum(1 for item in self.arrivals if item.finding == name) for name in ("after", "during", "before")}
        return Link(
            first_column=self.columns[0], second_column=self.columns[1], order=self.order, codes=len(self.shared),
            sent=self.sent, received=self.received, **count, wait=spread_of(list(self.waits())),
        )

    def found(self, finding: Finding) -> list[LinkedCase]:
        first_codes, second_codes = self._codes_of(self.first, 0), self._codes_of(self.second, 1)
        if finding == "not_arrived":
            return [
                LinkedCase(min(first_codes[i]), self.first.cases[i], self.first.ends[i], None, None)
                for i in sorted(self.not_arrived, key=lambda i: (self.first.ends[i], self.first.cases[i]))
            ]
        if finding == "no_origin":
            return [
                LinkedCase(min(second_codes[i]), None, None, self.second.cases[i], self.second.starts[i])
                for i in sorted(self.no_origin, key=lambda i: (self.second.starts[i], self.second.cases[i]))
            ]
        rows = [
            LinkedCase(
                min(first_codes[item.first] & second_codes[item.second]),
                self.first.cases[item.first], self.first.ends[item.first],
                self.second.cases[item.second], self.second.starts[item.second],
            )
            for item in self.arrivals if item.finding == finding
        ]
        # L'attesa piu' lunga, o chi e' partito piu' in anticipo.
        sign = -1 if finding == "after" else 1
        return sorted(rows, key=lambda row: (sign * ((row.second_start or 0) - (row.first_end or 0)), row.second_case or ""))

    def _codes_of(self, log: LogCodes, side: int) -> dict[int, set[str]]:
        found: dict[int, set[str]] = defaultdict(set)
        for code, indexes in log.columns[self.columns[side]].items():
            for index in indexes:
                found[index].add(code)
        return found


def _join(one: LogCodes, other: LogCodes, columns: Columns) -> _Joined:
    shared = frozenset(one.columns[columns[0]].keys() & other.columns[columns[1]].keys())
    order, swapped = _direction(one, other, columns, shared)
    if swapped:
        one, other, columns = other, one, (columns[1], columns[0])
    first_codes, second_codes = one.columns[columns[0]], other.columns[columns[1]]

    origins: dict[int, set[int]] = defaultdict(set)
    for code in shared:
        for index in second_codes[code]:
            origins[index].update(first_codes[code])
    arrivals = tuple(_arrival(one, other, index, origins[index]) for index in sorted(origins))
    waits = [other.starts[item.second] - one.ends[item.first] for item in arrivals if item.finding == "after"]
    usual_wait = percentile(waits, 0.9) if waits else 0.0

    # Un caso finito alla fine dell'altro file, o prima che cominci, puo' essere passato senza che si veda.
    begins, stops = _covered(other.starts)
    departed = {index for code in shared for index in first_codes[code]}
    sent, not_arrived = _side(
        one, first_codes, departed, lambda index: begins <= one.ends[index] and one.ends[index] + usual_wait <= stops
    )
    first_begins, _ = _covered(one.starts)
    _, first_stops = _covered(one.ends)
    received, no_origin = _side(
        other, second_codes, set(origins),
        lambda index: first_begins + usual_wait <= other.starts[index] <= first_stops,
    )
    return _Joined(one, other, columns, swapped, order, shared, arrivals, not_arrived, no_origin, sent, received)


def _direction(one: LogCodes, other: LogCodes, columns: Columns, shared: frozenset[str]) -> tuple[Order, bool]:
    """Quale dei due log viene prima, codice per codice, e se vanno scambiati."""
    if not shared:
        return "none", False
    first_codes, second_codes = one.columns[columns[0]], other.columns[columns[1]]
    ahead = behind = 0
    for code in shared:
        here = min((one.starts[i], one.ends[i]) for i in first_codes[code])
        there = min((other.starts[i], other.ends[i]) for i in second_codes[code])
        ahead += here < there
        behind += there < here
    decided = ahead + behind
    clear = decided >= len(shared) / 2 and max(ahead, behind) >= decided * CLEAR_SHARE
    return ("clear" if clear else "mixed"), behind > ahead


def _arrival(first: LogCodes, second: LogCodes, index: int, origins: set[int]) -> _Arrival:
    """Da quale caso dipende: fra quelli gia' iniziati l'ultimo a finire, che e' quello che si aspetta."""
    begins = second.starts[index]
    started = [origin for origin in origins if first.starts[origin] <= begins]
    if not started:
        return _Arrival(index, min(origins, key=lambda origin: (first.starts[origin], origin)), "before")
    awaited = max(started, key=lambda origin: (first.ends[origin], -origin))
    return _Arrival(index, awaited, "after" if first.ends[awaited] <= begins else "during")


def _side(
    log: LogCodes, codes: dict[str, tuple[int, ...]], linked: set[int], covered: Callable[[int], bool]
) -> tuple[Side, tuple[int, ...]]:
    coded = {index for indexes in codes.values() for index in indexes}
    alone = coded - linked
    missing = tuple(sorted(index for index in alone if covered(index)))
    return Side(
        cases=len(log.cases), linked=len(linked), missing=len(missing),
        outside=len(alone) - len(missing), uncoded=len(log.cases) - len(coded),
    ), missing


def _covered(moments: Sequence[float]) -> tuple[float, float]:
    return percentile(list(moments), _EDGE), percentile(list(moments), 1 - _EDGE)
