"""Abbinare documenti con importi o quantita': uno a uno, uno a molti, molti a uno.

Tre consegne e una fattura possono essere la stessa cosa: lo dicono i valori, se sommano.
Qui si abbina solo quando la combinazione e' **l'unica possibile**; se i valori ne
ammettono piu' di una, i documenti restano ambigui e lo si dice.

Non conosce fatture ne' consegne: riceve due elenchi di valori e una tolleranza.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import fsum

#: Oltre, le combinazioni che tornano per caso sono troppe per chiamarle prove.
MAX_PER_SIDE = 10
#: Oltre, si smette di cercare: l'abbinamento e' comunque ambiguo.
MAX_SOLUTIONS = 50
MAX_ATTEMPTS = 20_000
#: Mezzo centesimo: l'errore di una somma di decimali, non una tolleranza.
ROUNDING = 0.005

#: Posizioni dei documenti: (precedenti, successivi).
Group = tuple[tuple[int, ...], tuple[int, ...]]
#: Il lato e la posizione.
_Document = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Tolerance:
    #: Quota del valore precedente, da 0 a 1.
    share: float = 0.0
    #: Nella stessa unita' dei valori.
    absolute: float = 0.0

    def of(self, value: float) -> float:
        """Quanto ci si puo' scostare da ``value``: vale la piu' larga delle due."""
        return max(self.share * abs(value), self.absolute, ROUNDING)


@dataclass(frozen=True, slots=True)
class AmountMatch:
    #: L'unica combinazione possibile.
    certain: tuple[Group, ...] = ()
    #: Uno a uno con valori uguali: quale con quale lo dice solo l'ordine.
    by_order: tuple[Group, ...] = ()
    #: Piu' combinazioni possibili.
    ambiguous: tuple[Group, ...] = ()


def match_amounts(firsts: Sequence[float], seconds: Sequence[float], tolerance: Tolerance) -> AmountMatch:
    """Gli abbinamenti che i valori dimostrano. Le posizioni assenti dalla risposta non tornano con niente."""
    if not firsts or not seconds or max(len(firsts), len(seconds)) > MAX_PER_SIDE or min(*firsts, *seconds) <= 0:
        return AmountMatch()
    groups: set[Group] = {((*ones,), (whole,)) for whole, ones in _sums(firsts, seconds, tolerance)}
    groups |= {((whole,), (*others,)) for whole, others in _sums(seconds, firsts, tolerance)}
    # Prima si prova a far tornare tutto: una sola ripartizione completa e' la prova piu' forte.
    solutions = _covers(groups, len(firsts), len(seconds))
    if solutions is None:
        return _undecided([(tuple(range(len(firsts))), tuple(range(len(seconds))))], firsts, seconds)
    return _judge(solutions, firsts, seconds) if solutions else _partial(groups, firsts, seconds)


def _covers(groups: set[Group], firsts: int, seconds: int) -> list[frozenset[Group]] | None:
    """Tutti i modi di far tornare ogni documento, mescolando uno a molti e molti a uno; ``None`` se sono troppi da provare."""
    by_document: dict[_Document, list[tuple[Group, frozenset[_Document]]]] = defaultdict(list)
    for group in sorted(groups):
        documents = _documents(group)
        for document in documents:
            by_document[document].append((group, documents))
    every = [*((0, position) for position in range(firsts)), *((1, position) for position in range(seconds))]
    if any(document not in by_document for document in every):
        return []
    # Dal documento che ha meno possibilita': si scartano prima le strade che non portano a niente.
    every.sort(key=lambda document: len(by_document[document]))
    found: list[frozenset[Group]] = []
    attempts = 0

    def run(chosen: tuple[Group, ...], covered: frozenset[_Document]) -> None:
        nonlocal attempts
        attempts += 1
        if len(found) >= MAX_SOLUTIONS or attempts > MAX_ATTEMPTS:
            return
        if (following := next((document for document in every if document not in covered), None)) is None:
            found.append(frozenset(chosen))
            return
        for group, documents in by_document[following]:
            if not documents & covered:
                run((*chosen, group), covered | documents)

    run((), frozenset())
    return found if attempts <= MAX_ATTEMPTS else None


def _documents(group: Group) -> frozenset[_Document]:
    return frozenset((side, position) for side in (0, 1) for position in group[side])


def _judge(solutions: list[frozenset[Group]], firsts: Sequence[float], seconds: Sequence[float]) -> AmountMatch:
    if len(solutions) >= MAX_SOLUTIONS:
        return _undecided([(tuple(range(len(firsts))), tuple(range(len(seconds))))], firsts, seconds)
    shared = frozenset.intersection(*solutions)
    used_firsts = {position for group in shared for position in group[0]}
    used_seconds = {position for group in shared for position in group[1]}
    left = (
        tuple(position for position in range(len(firsts)) if position not in used_firsts),
        tuple(position for position in range(len(seconds)) if position not in used_seconds),
    )
    rest = _undecided([left], firsts, seconds) if left[0] else AmountMatch()
    return AmountMatch(tuple(sorted(shared)), rest.by_order, rest.ambiguous)


def _undecided(groups: Sequence[Group], firsts: Sequence[float], seconds: Sequence[float]) -> AmountMatch:
    by_order: list[Group] = []
    ambiguous: list[Group] = []
    for ones, others in groups:
        same = len(ones) == len(others) and len({*(firsts[i] for i in ones), *(seconds[i] for i in others)}) == 1
        if same:
            by_order += [((one,), (other,)) for one, other in zip(ones, others, strict=True)]
        else:
            ambiguous.append((ones, others))
    return AmountMatch(by_order=tuple(by_order), ambiguous=tuple(ambiguous))


def _partial(groups: set[Group], firsts: Sequence[float], seconds: Sequence[float]) -> AmountMatch:
    """Non torna tutto: si tengono i gruppi che tornano e che nessun altro gruppo contende."""
    certain: list[Group] = []
    contested: list[Group] = []
    for bundle in _bundles(groups):
        if len(bundle) == 1:
            certain.append(bundle[0])
        else:
            contested.append((
                tuple(sorted({position for group in bundle for position in group[0]})),
                tuple(sorted({position for group in bundle for position in group[1]})),
            ))
    rest = _undecided(contested, firsts, seconds)
    return AmountMatch(tuple(sorted(certain)), rest.by_order, rest.ambiguous)


def _sums(parts: Sequence[float], wholes: Sequence[float], tolerance: Tolerance) -> list[tuple[int, tuple[int, ...]]]:
    found = []
    for size in range(1, len(parts) + 1):
        for chosen in combinations(range(len(parts)), size):
            total = fsum(parts[position] for position in chosen)
            found += [(index, chosen) for index, whole in enumerate(wholes) if abs(total - whole) <= tolerance.of(whole)]
    return found


def _bundles(groups: set[Group]) -> list[list[Group]]:
    """I gruppi che si contendono almeno un documento stanno insieme."""
    bundles: list[tuple[frozenset[_Document], list[Group]]] = []
    for group in sorted(groups):
        documents = _documents(group)
        members = [group]
        apart = []
        for known, bundle in bundles:
            if known & documents:
                documents |= known
                members += bundle
            else:
                apart.append((known, bundle))
        bundles = [*apart, (documents, members)]
    return [members for _, members in bundles]
