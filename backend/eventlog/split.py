"""Un log diviso per i valori di una o piu' colonne: ogni gruppo di casi ha il suo file e il suo disegno.

Un export spesso mescola processi diversi - acquisti con e senza consegna, ordini di
piu' sedi - e un disegno solo li descriverebbe male tutti. Qui il consulente sceglie le
colonne che li distinguono; per ogni combinazione di valori si ottengono le righe originali di quei casi
e i blocchi del processo che seguono (``discovery``).
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.comparisons import MAX_GROUPS, MIN_GROUP_CASES, UnknownChoice, case_columns, combined
from backend.eventlog.discovery import Block, discover
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import EventLog
from backend.eventlog.readers import Table

Detail = Literal["essential", "balanced", "detailed"]


@dataclass(frozen=True, slots=True)
class _Level:
    #: Un passo entra nel disegno se compare almeno in questa quota di casi.
    step_share: float
    #: Quanto un passaggio deve essere raro per non decidere la forma (``discover``). ``None``: lo sceglie il log.
    rare: float | None


#: "balanced" e "detailed" scelgono da soli quanto semplificare le strade: il disegno che distingue
#: meglio i casi veri da quelli alterati (``adaptive``). Cambia quanti passi rari ci entrano: con quelli
#: sotto il 5% dei casi Sepsis e le multe hanno molti piu' incroci, senza spiegare piu' casi.
_LEVELS: dict[Detail, _Level] = {
    "essential": _Level(step_share=0.10, rare=0.40),
    "balanced": _Level(step_share=0.05, rare=None),
    "detailed": _Level(step_share=0.01, rare=None),
}


#: Oltre, il disegno non si legge piu' e impaginarlo dura minuti: restano i passi piu' frequenti.
MAX_STEPS = 60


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

    payload: bytes
    delimiter: str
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
    delimiter = table.delimiter or ","
    out = io.BytesIO()
    # Direttamente in byte: un testo intero in memoria ne occuperebbe quattro volte tanti.
    text = io.TextIOWrapper(out, encoding="utf-8", newline="", write_through=True)
    writer = csv.writer(text, delimiter=delimiter, lineterminator="\n")
    writer.writerow(table.header)
    positions = [table.header.index(name) for name in mapping.case_id]
    rows = 0
    for row in table.rows:
        # Lo stesso identificativo che ``apply_mapping`` da' al caso.
        if mapping.joiner.join(row[position].strip() for position in positions) in cases:
            writer.writerow(row)
            rows += 1
    text.flush()
    return Part(out.getvalue(), delimiter, rows, _sketch(log, cases, detail))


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
    return Group(value, len(inside), sum(len(by_case[case]) for case in inside), _sketch(log, inside, detail))


def _sketch(log: EventLog, cases: Iterable[str], detail: Detail) -> Sketch:
    level = _LEVELS[detail]
    by_case = log.cases()
    variants = Counter(tuple(event.activity for event in by_case[case]) for case in cases)
    having: Counter[str] = Counter()
    for trace, times in variants.items():
        for step in set(trace):
            having[step] += times
    enough = variants.total() * level.step_share
    ordered = sorted(having.items(), key=lambda item: (-item[1], item[0]))
    # Tanti passi, tutti rari: meglio il piu' frequente che un foglio vuoto.
    kept = {step for step, count in ordered[:MAX_STEPS] if count >= enough} or {ordered[0][0]}
    visible: Counter[tuple[str, ...]] = Counter()
    for trace, times in variants.items():
        visible[tuple(step for step in trace if step in kept)] += times
    block = discover_adaptive(visible) if level.rare is None else discover(visible, rare=level.rare)
    drawn = block.steps()
    return Sketch(
        block=block,
        steps=tuple(step for step, _ in ordered if step in drawn),
        left_out=tuple(StepCases(step, count) for step, count in ordered if step not in drawn),
    )
