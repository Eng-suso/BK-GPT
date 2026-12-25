"""Rami che vanno avanti insieme e hanno un'attivita' in comune: di quale ramo e' ogni sua comparsa.

Le possibilita' sono quasi sempre poche, perche' le attivita' in comune sono poche. Provarle tutte da' la risposta
esatta, e ogni ramo ricorda le risposte che ha gia' dato.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import product
from math import prod

from backend.eventlog.discovery import Trace

#: Oltre tante possibilita' si passa al conto che segue il disegno passo per passo.
MOST_WAYS = 256


def ways_to_share(trace: Trace, branches: Sequence[frozenset[str]]) -> Iterator[list[Trace]] | None:
    """Tutti i modi di dividere il caso fra i rami, o ``None`` se sono troppi. Ogni passo e' di almeno un ramo."""
    owners = {step: [at for at, steps in enumerate(branches) if step in steps] for step in set(trace)}
    shared = [step for step in trace if len(owners[step]) > 1]
    if prod(len(owners[step]) for step in shared) > MOST_WAYS:
        return None
    return _divided(trace, owners, shared, len(branches))


def _divided(trace: Trace, owners: dict[str, list[int]], shared: list[str], branches: int) -> Iterator[list[Trace]]:
    seen: set[tuple[Trace, ...]] = set()
    for chosen in product(*(owners[step] for step in shared)):
        choice = iter(chosen)
        parts: list[list[str]] = [[] for _ in range(branches)]
        for step in trace:
            mine = owners[step]
            parts[mine[0] if len(mine) == 1 else next(choice)].append(step)
        found = tuple(map(tuple, parts))
        if found not in seen:
            seen.add(found)
            yield list(found)
