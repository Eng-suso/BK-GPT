"""Abbinare documenti con importi o quantita': uno a uno, uno a molti, molti a uno.

Tre consegne e una fattura possono essere la stessa cosa: lo dicono i valori, se sommano.
Qui si abbina solo quando la combinazione e' **l'unica possibile**; se i valori ne
ammettono piu' di una, i documenti restano ambigui e lo si dice.

Non conosce fatture ne' consegne: riceve due elenchi di valori e una tolleranza.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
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
    # Prima si prova a far tornare tutto: una sola ripartizione completa e' la prova piu' forte.
    for solutions in (_covers(firsts, seconds, tolerance, second_is_whole=True), _covers(seconds, firsts, tolerance, second_is_whole=False)):
        if solutions:
            return _judge(solutions, firsts, seconds)
    return _partial(firsts, seconds, tolerance)


@dataclass(slots=True)
class _Search:
    parts: Sequence[float]
    wholes: Sequence[float]
    limits: list[float]
    chosen: list[int] = field(default_factory=list)
    found: list[tuple[int, ...]] = field(default_factory=list)
    attempts: int = 0

    def run(self, sums: list[float]) -> None:
        if len(self.found) >= MAX_SOLUTIONS or self.attempts > MAX_ATTEMPTS:
            return
        self.attempts += 1
        if len(self.chosen) == len(self.parts):
            if all(abs(total - whole) <= limit for total, whole, limit in zip(sums, self.wholes, self.limits, strict=True)):
                self.found.append(tuple(self.chosen))
            return
        part = self.parts[len(self.chosen)]
        for index, (total, whole, limit) in enumerate(zip(sums, self.wholes, self.limits, strict=True)):
            if total + part <= whole + limit:
                self.chosen.append(index)
                self.run([*sums[:index], total + part, *sums[index + 1:]])
                self.chosen.pop()


def _covers(parts: Sequence[float], wholes: Sequence[float], tolerance: Tolerance, *, second_is_whole: bool) -> list[frozenset[Group]]:
    """Tutti i modi di dividere ``parts`` fra ``wholes`` in cui ogni somma torna; vuoto se nessuno o troppi da provare."""
    limits = [tolerance.of(whole) for whole in wholes]
    if len(parts) < len(wholes) or abs(fsum(parts) - fsum(wholes)) > fsum(limits):
        return []
    search = _Search(parts, wholes, limits)
    search.run([0.0] * len(wholes))
    if search.attempts > MAX_ATTEMPTS:
        return []
    solutions: list[frozenset[Group]] = []
    for chosen in search.found:
        groups: list[Group] = [(tuple(part for part, index in enumerate(chosen) if index == whole), (whole,)) for whole in range(len(wholes))]
        solutions.append(frozenset(group if second_is_whole else (group[1], group[0]) for group in groups))
    return solutions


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


def _partial(firsts: Sequence[float], seconds: Sequence[float], tolerance: Tolerance) -> AmountMatch:
    """Non torna tutto: si tengono i gruppi che tornano e che nessun altro gruppo contende."""
    groups: set[Group] = {((*ones,), (whole,)) for whole, ones in _sums(firsts, seconds, tolerance)}
    groups |= {((whole,), (*others,)) for whole, others in _sums(seconds, firsts, tolerance)}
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
    bundles: list[tuple[set[tuple[int, int]], list[Group]]] = []
    for group in sorted(groups):
        documents = {(side, position) for side in (0, 1) for position in group[side]}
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
