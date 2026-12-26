"""Gli oggetti che non si comportano come gli altri, e perche'.

Insolito non vuol dire sbagliato: ogni motivo dice quanti oggetti fanno cosi' e fra quanti, e l'evento che lo mostra.
Si guardano relazioni fra attivita', non passaggi diretti: due attivita' che si svolgono in parallelo si alternano senza
che nulla sia insolito.

- **Attivita'**: una che quasi nessuno ha, due che non stanno mai insieme, una che manca dove c'e' sempre, una ripetuta,
  una fuori ordine. «Quasi nessuno» e' una quota che con il 95% di confidenza sta sotto ``RARE``: una strada rara ma
  regolare non lo e', e con pochi oggetti non si dice niente.
- **Misure**: un'attesa, o un numero di oggetti collegati, molto oltre quello degli altri.
- **Esecutore**: chi quasi mai svolge quell'attivita', dove di solito la svolge qualcun altro.

Una mancanza si dice solo di un oggetto concluso e visto dall'inizio.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from backend.eventlog.lifecycles import object_names
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.object_rules import Endings, Views
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.rules import Checker, begin, person
from backend.eventlog.workbench import Prepared

ReasonKind = Literal["activity", "together", "missing", "repeat", "early", "late", "wait", "performer", "linked", "unlinked"]
#: Prima quelli che spiegano gli altri: un'attivita' estranea porta con se' anche un esecutore insolito.
ORDER: tuple[ReasonKind, ...] = ("activity", "together", "missing", "repeat", "early", "late", "wait", "performer", "linked", "unlinked")

#: Sotto questa quota un comportamento e' insolito.
RARE = 0.02
#: Per una persona: quota dei suoi eventi. Ne ha meno di un'attivita', e il margine e' piu' largo.
RARE_FOR_PERSON = 0.05
#: Il 95% di confidenza, da un lato solo.
_Z = 1.645
#: Fin dove arriva una coda regolare, sui logaritmi: oltre il 95% dei valori, tante volte la distanza fra il 75% e il 95%.
#: Vale circa 3,8 deviazioni di una lognormale. Si guarda solo la parte alta: le attese quasi nulle sono spesso un'altra
#: specie di attesa; e non il 99%, che poche anomalie bastano a spostare.
_FAR = 2.2
#: Un'attesa piu' corta di questa quota della durata solita non interessa a nessuno.
_WORTH = 0.05
#: Quanti oggetti possono avere una misura fuori scala, prima che siano semplicemente di due specie.
_FEW = 0.05
#: Sotto questi confronti una misura non ha un «solito».
MIN_MEASURES = 30
#: Attivita' diverse guardate a coppie, le piu' frequenti.
MAX_ACTIVITIES = 300


@dataclass(frozen=True, slots=True)
class Reason:
    kind: ReasonKind
    #: L'attivita', o il tipo di oggetti collegati.
    name: str
    #: L'altra attivita' (``together``, ``missing``, ``early`` e ``late``: prima o dopo di lei), o l'esecutore.
    other: str = ""
    #: Quanti fanno cosi', fra quanti: oggetti, o eventi per ``performer``.
    seen: int = 0
    among: int = 0
    #: La misura dell'oggetto e quella solita (mediana), per ``wait`` e ``linked``.
    value: float | None = None
    usual: float | None = None
    #: La riga del file che lo mostra.
    row: int | None = None


@dataclass(frozen=True, slots=True)
class Anomaly:
    object: str
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class Anomalies:
    object_type: str
    choices: tuple[str, ...]
    objects: int
    concluded: int
    closed_by: tuple[str, ...]
    steps: tuple[str, ...]
    found: tuple[Anomaly, ...]


def anomalies(prepared: Prepared, *, object_type: str | None = None, closed_by: Sequence[str] = (), endings: Endings | None = None) -> Anomalies:
    """Gli oggetti insoliti di un tipo; senza, del caso del log. Prima quelli con piu' motivi.

    Raises:
        UnknownObjectType: il log non ha oggetti di quel tipo.
    """
    name = object_type or prepared.mapped()[1].case_type()
    chosen = tuple(sorted((kind, tuple(steps)) for kind, steps in (endings or {}).items()))
    key = ("anomalies", name, tuple(closed_by), chosen)
    if key not in prepared.answers:
        views = Views(prepared, closed_by, endings or {})
        view = views.of(name)
        if view is None:
            raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{name}».")
        others = {kind: other for kind in object_names(prepared) if kind != name and (other := views.of(kind)) is not None}
        prepared.answers[key] = Anomalies(
            object_type=name, choices=tuple(object_names(prepared)), objects=len(view.cases), concluded=len(view.concluded),
            closed_by=view.closed_by, steps=view.steps, found=_find(view, others),
        )
    return prepared.answers[key]


def rare(count: np.ndarray | float, among: np.ndarray | float, share: float = RARE) -> np.ndarray:
    """Se la quota sta sotto ``share`` con il 95% di confidenza (limite superiore di Wilson)."""
    total = np.maximum(np.asarray(among, dtype=np.float64), 1.0)
    part = np.asarray(count, dtype=np.float64) / total
    square = _Z * _Z
    upper = (part + square / (2 * total) + _Z * np.sqrt(part * (1 - part) / total + square / (4 * total * total))) / (1 + square / total)
    return upper < share


def _where(chosen: np.ndarray) -> list[int]:
    found: list[int] = np.flatnonzero(chosen).tolist()
    return found


def _find(view: Checker, others: dict[str, Checker]) -> tuple[Anomaly, ...]:
    found: dict[str, list[Reason]] = defaultdict(list)
    for one, reason in (*_activities(view), *_waits(view), *_people(view), *_links(view, others)):
        found[one].append(reason)
    listed = [Anomaly(one, tuple(sorted(reasons, key=lambda item: (ORDER.index(item.kind), item.seen)))) for one, reasons in found.items()]
    return tuple(sorted(listed, key=lambda item: (-len(item.reasons), ORDER.index(item.reasons[0].kind), item.object)))


# --------------------------------------------------------------------------- #
# Quali attivita', quante volte, in che ordine
# --------------------------------------------------------------------------- #


def _activities(view: Checker) -> list[tuple[str, Reason]]:
    objects = list(view.cases)
    names = view.steps[:MAX_ACTIVITIES]
    column = {name: position for position, name in enumerate(names)}
    # La prima volta che ogni oggetto fa ogni attivita', come posto nella sua storia; -1 se non la fa.
    place: np.ndarray = np.full((len(objects), len(names)), -1, dtype=np.int32)
    times = np.zeros_like(place)
    for index, one in enumerate(objects):
        for at, event in enumerate(view.cases[one]):
            position = column.get(event.activity)
            if position is not None:
                if times[index, position] == 0:
                    place[index, position] = at
                times[index, position] += 1
    has = place >= 0
    # Una mancanza si dice solo di chi si e' visto per intero.
    whole = np.array([one in view.concluded and one not in view.cut_at_start for one in objects])
    total = has.sum(0)
    found: list[tuple[str, Reason]] = []

    def add(index: int, reason: Reason) -> None:
        found.append((objects[index], reason))

    def row(index: int, at: int) -> int | None:
        return view.cases[objects[index]][at].source_row

    odd = rare(total, len(objects))
    for position in _where(odd):
        for index in _where(has[:, position]):
            add(index, Reason("activity", names[position], seen=int(total[position]), among=len(objects), row=row(index, int(place[index, position]))))

    again = (times > 1).sum(0)
    for position in _where(rare(again, total) & ~odd):
        for index in _where(times[:, position] > 1):
            second = [at for at, event in enumerate(view.cases[objects[index]]) if event.activity == names[position]][1]
            add(index, Reason("repeat", names[position], seen=int(again[position]), among=int(total[position]), row=row(index, second)))

    common = np.array(_where(~odd), dtype=np.int64)
    for index, reason in _pairs(names, common, place, has, whole, row):
        add(index, reason)
    return found


def _pairs(
    names: Sequence[str], common: np.ndarray, place: np.ndarray, has: np.ndarray, whole: np.ndarray, row: Callable[[int, int], int | None],
) -> list[tuple[int, Reason]]:
    """Un motivo per attivita' e specie, il piu' netto: chi ne salta una manca a tutte le altre."""
    best: dict[tuple[int, ReasonKind, int], Reason] = {}
    turned: dict[int, list[tuple[int, int, int, int]]] = defaultdict(list)

    def keep(index: int, kind: ReasonKind, position: int, reason: Reason) -> None:
        held = best.get((index, kind, position))
        if held is None or reason.among > held.among:
            best[index, kind, position] = reason

    for one in common.tolist():
        both = has & has[:, [one]]
        counted, seen = both.sum(0), (both & whole[:, None]).sum(0)
        without = seen[one] - seen
        for other in common[(without[common] > 0) & rare(without[common], seen[one])].tolist():
            for index in _where(whole & has[:, one] & ~has[:, other]):
                keep(index, "missing", other, Reason("missing", names[other], names[one], int(without[other]), int(seen[one]), row=row(index, int(place[index, one]))))
        for other in common[(common > one) & (counted[common] > 0)].tolist():
            joint, smaller = int(counted[other]), int(min(counted[one], has[:, other].sum()))
            if rare(joint, smaller):
                for index in _where(both[:, other]):
                    early, late = sorted((one, other), key=lambda position: place[index, position])
                    keep(index, "together", late, Reason("together", names[late], names[early], joint, smaller, row=row(index, int(place[index, late]))))
                continue
            before = both[:, other] & (place[:, one] < place[:, other])
            first = int(before.sum())
            for unusual, count, early, late in ((before, first, one, other), (both[:, other] & ~before, joint - first, other, one)):
                if count and rare(count, joint):
                    for index in _where(unusual):
                        turned[index].append((early, late, count, joint))
    found = [(index, reason) for (index, _, _), reason in best.items()]
    for index, pairs in turned.items():
        # Un'attivita' spostata inverte l'ordine con tutte quelle che ha scavalcato: il motivo e' uno, lei.
        moved = Counter(position for early, late, _, _ in pairs for position in (early, late)).most_common(1)[0][0]
        early, late, count, joint = max((pair for pair in pairs if moved in pair[:2]), key=lambda pair: pair[3])
        kind: ReasonKind
        kind, other = ("early", late) if moved == early else ("late", early)
        found.append((index, Reason(kind, names[moved], names[other], count, joint, row=row(index, int(place[index, moved])))))
    return found


# --------------------------------------------------------------------------- #
# Misure ed esecutori
# --------------------------------------------------------------------------- #


def _waits(view: Checker) -> list[tuple[str, Reason]]:
    """L'attesa piu' lunga del solito prima di un'attivita', dopo la stessa attivita'."""
    taken: dict[tuple[str, str], list[tuple[float, str, CanonicalEvent]]] = defaultdict(list)
    for one, events in view.cases.items():
        previous, ready = None, None
        for event in events:
            if previous is not None and ready is not None:
                taken[previous, event.activity].append((max(0.0, (begin(event) - ready).total_seconds()), one, event))
            previous, ready = event.activity, event.end if ready is None else max(ready, event.end)
    lasting = [(max(event.end for event in events) - begin(events[0])).total_seconds() for one, events in view.cases.items() if one in view.concluded]
    worth = _WORTH * float(np.median(lasting)) if lasting else 0.0
    found = []
    for (before, activity), waits in taken.items():
        far = _far([wait for wait, _, _ in waits], RARE)
        for index in far:
            wait, one, event = waits[index]
            if wait < worth:
                continue
            usual = float(np.median([item[0] for item in waits]))
            found.append((one, Reason("wait", activity, before, len(far), len(waits), wait, usual, event.source_row)))
    return found


def _far(values: Sequence[float], most: float, least: float = 0.0) -> list[int]:
    if len(values) < MIN_MEASURES:
        return []
    scale = np.log1p(np.asarray(values, dtype=np.float64))
    low, high = np.quantile(scale, (0.75, 0.95))
    far = np.flatnonzero(scale > high + _FAR * max(high - low, least))
    # Se sono in tanti non e' una stranezza: gli oggetti sono di due specie.
    return far.tolist() if rare(len(far), len(values), most) else []


def _people(view: Checker) -> list[tuple[str, Reason]]:
    who = [(event, name) for event in view.log_events if (name := person(event)) is not None]
    pair = Counter((name, event.activity) for event, name in who)
    works, done = Counter(name for _, name in who), Counter(event.activity for event, _ in who)
    usual = {activity: count / max(1, len(who)) for activity, count in done.items()}
    seldom = {key for key, count in pair.items() if rare(count, works[key[0]], min(RARE_FOR_PERSON, usual[key[1]] / 4))}
    # Un quarto del solito, con la stessa confidenza: chi ha lavorato poco non ha ancora un'abitudine.
    # Se la svolgono in tanti ogni tanto, e' un'attivita' di tutti: nessuno e' insolito.
    by_them = Counter[str]()
    for name, activity in seldom:
        by_them[activity] += pair[name, activity]
    odd = {key for key in seldom if rare(by_them[key[1]], done[key[1]])}
    # Una volta per oggetto, sul primo evento: se la ripete e' lo stesso segnale.
    first: dict[tuple[str, str, str], CanonicalEvent] = {}
    for event, name in who:
        if (name, event.activity) in odd:
            first.setdefault((event.case_id, event.activity, name), event)
    return [
        (one, Reason("performer", activity, name, pair[name, activity], works[name], row=event.source_row))
        for (one, activity, name), event in first.items()
    ]


def _links(view: Checker, others: dict[str, Checker]) -> list[tuple[str, Reason]]:
    found = []
    for kind, other in others.items():
        around: dict[int, list[str]] = defaultdict(list)
        for event in other.log_events:
            if event.source_row is not None:
                around[event.source_row].append(event.case_id)
        held = {one: {code for event in events for code in around.get(event.source_row or 0, ())} for one, events in view.cases.items()}
        counts = [len(codes) for codes in held.values()]
        objects = list(held)
        usual = float(np.median(counts))
        for index in _far(counts, _FEW, least=np.log(1.5)):
            most = sum(count >= counts[index] for count in counts)
            found.append((objects[index], Reason("linked", kind, "", most, len(counts), counts[index], usual)))
        whole = [one for one in objects if one in view.concluded and one not in view.cut_at_start]
        none = [one for one in whole if not held[one]]
        if none and rare(len(none), len(whole)):
            found += [(one, Reason("unlinked", kind, "", len(none), len(whole), 0.0, usual)) for one in none]
    return found
