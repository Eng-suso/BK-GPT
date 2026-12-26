"""Un log diviso per i valori di una o piu' colonne: ogni gruppo di casi ha il suo file e il suo disegno.

Un export spesso mescola processi diversi - acquisti con e senza consegna, ordini di
piu' sedi - e un disegno solo li descriverebbe male tutti. Qui il consulente sceglie le
colonne che li distinguono; per ogni combinazione di valori si ottengono le righe originali di quei casi
e i blocchi del processo che seguono (``discovery``).
"""

from __future__ import annotations

import csv
import io
import tempfile
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import pairwise
from typing import Literal

from backend.eventlog.compact import Compact, compacted
from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.balance import discover_balanced, only
from backend.eventlog.comparisons import MAX_GROUPS, MIN_GROUP_CASES, UnknownChoice, case_columns, combined
from backend.eventlog.discovery import Block, discover
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import EventLog
from backend.eventlog.ocel import Ocel
from backend.eventlog.ocel_writing import write
from backend.eventlog.ordered import in_usual_order
from backend.eventlog.readers import Table

Detail = Literal["essential", "balanced", "detailed"]


#: Un passo entra nel disegno se compare almeno in questa quota di casi. "essential" ignora anche i
#: passaggi meno frequenti (``discover``). "detailed" sceglie da solo quanto semplificare: il disegno che
#: distingue meglio i casi veri da quelli alterati (``adaptive``). "balanced" sceglie passi e percorsi
#: insieme: piu' casi spiegati possibile senza strade che nessuno prende (``balance``).
_STEP_SHARE: dict[Detail, float] = {"essential": 0.10, "balanced": 0.0, "detailed": 0.01}
_ESSENTIAL_RARE = 0.40

#: Gli ultimi disegni calcolati, per impronta dei casi: chi guarda i gruppi poi ne crea i processi.
#: L'impronta, non i casi, che possono occupare molta memoria.
_DRAWN: dict[bytes, Block] = {}
_MAX_DRAWN = 32

#: Oltre, restano i passi piu' frequenti: il disegno non si legge piu' e impaginarlo dura minuti.
MAX_STEPS = 60
#: Il disegno dettagliato si chiede per vedere tutto, e i passi che mancano fanno sembrare irregolari casi normali. Ne tiene di
#: piu' se il processo e' regolare: quasi tutti i passaggi (``_MOST``) stanno in poche coppie di passi per ognuno.
MAX_STEPS_WHEN_REGULAR, _PAIRS_EACH, _MOST = 100, 4, 0.95


@dataclass(frozen=True, slots=True)
class StepCases:
    activity: str
    cases: int


@dataclass(frozen=True, slots=True)
class Sketch:
    """Il disegno di un gruppo, prima di essere un BPMN."""

    block: Block
    steps: tuple[str, ...]
    left_out: tuple[StepCases, ...]


@dataclass(frozen=True, slots=True)
class Group:
    value: str | None
    cases: int
    events: int
    sketch: Sketch


@dataclass(frozen=True, slots=True)
class Split:
    #: Le colonne che dividono i casi, con quanti gruppi fanno.
    columns: tuple[tuple[str, int], ...]
    groups: tuple[Group, ...]
    other_groups: int
    ungrouped_cases: int


@dataclass(frozen=True, slots=True)
class Part:
    """Un gruppo pronto per diventare un processo."""

    payload: Compact
    format: str
    delimiter: str | None
    rows: int
    sketch: Sketch


def split_groups(
    log: EventLog, table: Table, mapping: ColumnMapping, *, column: str | None, also: Sequence[str] = (), detail: Detail
) -> Split:
    """I gruppi che ``column`` fa dei casi, i piu' numerosi prima. Senza colonna, un gruppo con tutti.

    Con ``also`` un gruppo e' una combinazione dei valori di tutte le colonne.

    Raises:
        UnknownChoice: la colonna non c'e' o non divide i casi in gruppi.
        ValueError: il log non ha eventi validi.
    """
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: niente da disegnare.")
    found = case_columns(log.cases(), table, mapping)
    columns = tuple(sorted(
        ((name, len(_big_enough(values.values()))) for name, values in found.items()), key=lambda item: (item[1], item[0])
    ))
    if column is None:
        return Split(columns, (_group(log, None, log.cases(), detail),), 0, 0)
    values = _values(found, (column, *also))
    sizes = Counter(value for value in values.values() if value)
    shown = _big_enough(values.values())[:MAX_GROUPS]
    members: dict[str, list[str]] = {value: [] for value in shown}
    for case, value in values.items():
        if value in members:
            members[value].append(case)
    return Split(
        columns=columns,
        groups=tuple(_group(log, value, cases, detail) for value, cases in members.items()),
        other_groups=len(sizes) - len(shown),
        ungrouped_cases=sum(1 for value in values.values() if not value),
    )


def cut_out(
    log: EventLog, table: Table, mapping: ColumnMapping, *,
    column: str | None, also: Sequence[str] = (), value: str | None, detail: Detail,
) -> Part:
    """Le righe originali dei casi del gruppo, comprese quelle che il mapping aveva scartato, e il loro disegno.

    Raises:
        UnknownChoice: la colonna o il valore non ci sono.
        ValueError: il log non ha eventi validi.
    """
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: niente da disegnare.")
    cases = set(log.cases())
    if column is not None:
        values = _values(case_columns(log.cases(), table, mapping), (column, *also))
        cases = {case for case, found in values.items() if found == value}
        if not cases or not value:
            raise UnknownChoice(f"Nelle colonne scelte non c'è il gruppo «{value}».")
    if table.linked is not None:
        part = _only(table.linked.source, mapping.case_type(), cases)
        return Part(compacted(write(part, "json").content), "ocel-json", None, len(part.events), sketch(log, cases, detail))
    delimiter = table.delimiter or ","
    positions = [table.header.index(name) for name in mapping.case_id]
    rows = 0
    # Su disco: in memoria un gruppo grande peserebbe quanto il file del consulente.
    with tempfile.TemporaryFile() as out:
        text = io.TextIOWrapper(out, encoding="utf-8", newline="")
        writer = csv.writer(text, delimiter=delimiter, lineterminator="\n")
        writer.writerow(table.header)
        for row in table.rows:
            # Lo stesso identificativo che ``apply_mapping`` da' al caso.
            if mapping.joiner.join(row[position].strip() for position in positions) in cases:
                writer.writerow(row)
                rows += 1
        text.flush()
        out.seek(0)
        rewritten = compacted(out)
    return Part(rewritten, "csv", delimiter, rows, sketch(log, cases, detail))


def _only(log: Ocel, case_type: str, cases: set[str]) -> Ocel:
    """Gli eventi che toccano quei casi, con tutti i loro oggetti tranne i casi degli altri gruppi."""
    dropped = {one.id for one in log.objects if one.type == case_type} - cases
    events = [
        event._replace(links=tuple([link for link in event.links if link.target not in dropped]))
        for event in log.events if any(link.target in cases for link in event.links)
    ]
    kept = {link.target for event in events for link in event.links}
    objects = [
        one._replace(links=tuple([link for link in one.links if link.target in kept])) for one in log.objects if one.id in kept
    ]
    return replace(log, events=events, objects=objects)


def _values(found: dict[str, dict[str, str]], columns: Sequence[str]) -> dict[str, str]:
    for column in columns:
        if column not in found:
            raise UnknownChoice(f"La colonna «{column}» non divide i casi in gruppi.")
    return combined([found[column] for column in dict.fromkeys(columns)])


def _big_enough(values: Iterable[str]) -> list[str]:
    sizes = Counter(value for value in values if value)
    return [value for value, size in sorted(sizes.items(), key=lambda item: (-item[1], item[0])) if size >= MIN_GROUP_CASES]


def _group(log: EventLog, value: str | None, cases: Iterable[str], detail: Detail) -> Group:
    inside = list(cases)
    by_case = log.cases()
    return Group(value, len(inside), sum(len(by_case[case]) for case in inside), sketch(log, inside, detail))


def sketch(log: EventLog, cases: Iterable[str], detail: Detail) -> Sketch:
    paths = log.paths()
    inside = Counter(tuple(paths[case]) for case in cases)
    variants: Counter[tuple[str, ...]] = Counter()
    # Quanti casi hanno ogni passo: un caso con tre documenti conta una volta.
    having: Counter[str] = Counter()
    for traces, times in inside.items():
        for trace in traces:
            variants[trace] += times
        for step in {step for trace in traces for step in trace}:
            having[step] += times
    enough = inside.total() * _STEP_SHARE[detail]
    ordered = sorted(having.items(), key=lambda item: (-item[1], item[0]))
    # Tanti passi, tutti rari: meglio il piu' frequente che un foglio vuoto.
    most = MAX_STEPS
    if detail == "detailed" and len(ordered) > MAX_STEPS and _regular(variants, {step for step, _ in ordered[:MAX_STEPS_WHEN_REGULAR]}):
        most = MAX_STEPS_WHEN_REGULAR
    kept = {step for step, count in ordered[:most] if count >= enough} or {ordered[0][0]}
    block = _drawn(only(variants, kept), detail)
    steps = block.steps()
    return Sketch(
        block=block,
        steps=tuple(step for step, _ in ordered if step in steps),
        left_out=tuple(StepCases(step, count) for step, count in ordered if step not in steps),
    )


def _regular(variants: Counter[tuple[str, ...]], steps: set[str]) -> bool:
    pairs: Counter[tuple[str, str]] = Counter()
    for trace, times in only(variants, steps).items():
        for pair in pairwise(trace):
            pairs[pair] += times
    return sum(times for _, times in pairs.most_common(_PAIRS_EACH * len(steps))) >= _MOST * pairs.total()


def _drawn(variants: Counter[tuple[str, ...]], detail: Detail) -> Block:
    mark = sha256(detail.encode())
    for item in sorted(variants.items()):
        mark.update(repr(item).encode())
    key = mark.digest()
    block = _DRAWN.get(key)
    if block is None:
        if detail == "balanced":
            block = discover_balanced(variants)
        elif detail == "detailed":
            block = discover_adaptive(variants)
        else:
            block = in_usual_order(discover(variants, rare=_ESSENTIAL_RARE), variants)
        _DRAWN[key] = block
        while len(_DRAWN) > _MAX_DRAWN:
            _DRAWN.pop(next(iter(_DRAWN)), None)
    return block
