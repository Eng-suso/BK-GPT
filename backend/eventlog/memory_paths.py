"""Un percorso che ricorda da dove si e' passati.

Collegare ogni passo a quelli che lo seguono dimentica il resto: se dopo il controllo si puo' rifare il lavoro solo quando
la richiesta era urgente, un nodo solo per il controllo permette di rifarlo sempre. Qui un nodo si divide quando, a
seconda di dove si arriva, un seguito che altrimenti e' frequente non capita mai. La divisione di un nodo ne fa
vedere altre piu' avanti, percio' si ripete: cosi' la memoria arriva lontano quanto serve.

E' l'idea degli automi imparati dai casi (Carrasco e Oncina, 1994), partendo dal percorso senza memoria e dividendo
solo dove i dati lo provano.
"""

from __future__ import annotations

from collections import Counter

import numpy as np
from numpy.typing import NDArray

#: Quanti nodi avanti si guarda per dire che il seguito e' diverso.
_AHEAD = 3
#: Volte in cui un seguito dovrebbe capitare perche' non vederlo mai non sia fortuna, e quota di errori di registrazione.
_EXPECTED, _ERRORS = 16, 0.05
#: Oltre tante copie dei nodi il disegno non si legge piu'.
_MAX_COPIES = 3
#: Da dove si arriva al primo nodo di un caso.
_BEGIN = -1

#: I nodi visitati da un caso, in ordine.
type Walk = tuple[int, ...]


def with_memory(walks: Counter[Walk], nodes: int) -> tuple[list[int], dict[Walk, Walk]]:
    """Di quale nodo e' ogni copia, e i casi sulle copie."""
    visits = _Visits(walks, nodes)
    node_of = list(range(nodes))
    waiting = set(node_of)
    while waiting:
        # Dal primo: dividere un nodo puo' farne vedere un altro piu' avanti, che torna fra quelli da guardare.
        copy = min(waiting)
        waiting.discard(copy)
        groups = visits.origins_apart(copy)
        if len(node_of) + len(groups) - 1 > _MAX_COPIES * nodes:
            continue
        for origins in groups[1:]:
            waiting |= {copy, len(node_of)} | visits.move(copy, origins, len(node_of))
            node_of.append(node_of[copy])
    # Dividendo piu' avanti, una copia di prima puo' restare senza casi.
    used, place = np.unique(visits.copy, return_inverse=True)
    ends: NDArray[np.int64] = np.cumsum([len(walk) for walk in walks])
    copies = place.tolist()
    return [node_of[copy] for copy in used.tolist()], {
        walk: tuple(copies[end - len(walk):end]) for walk, end in zip(walks, ends.tolist(), strict=True)
    }


class _Visits:
    """Le visite di tutti i casi in fila: a quale copia, da quale si arriva, e che cosa segue."""

    def __init__(self, walks: Counter[Walk], nodes: int) -> None:
        self.copy = np.array([node for walk in walks for node in walk])
        self._origin = np.array([origin for walk in walks for origin in (_BEGIN, *walk[:-1])])
        self._times: NDArray[np.float64] = np.repeat(np.array(list(walks.values()), float), [len(walk) for walk in walks])
        #: Il posto della visita dopo, nello stesso caso; ``-1`` se e' l'ultima.
        last: NDArray[np.int64] = np.cumsum([len(walk) for walk in walks]) - 1
        self._next = np.arange(1, len(self.copy) + 1)
        self._next[last] = -1
        #: Ogni seguito ha una colonna: quanti nodi avanti, e quale nodo. L'ultima di ogni gruppo e' la fine, poi c'e' il vuoto.
        self._columns = _AHEAD * (nodes + 2)
        ahead = []
        for walk in walks:
            beyond = (*walk, nodes, *(nodes + 1,) * _AHEAD)
            ahead += [beyond[at + 1:at + 1 + _AHEAD] for at in range(len(walk))]
        self._ahead = np.array(ahead) + np.arange(_AHEAD) * (nodes + 2)
        self._empty: NDArray[np.int64] = nodes + 1 + np.arange(_AHEAD) * (nodes + 2)

    def origins_apart(self, copy: int) -> list[list[int]]:
        """Le provenienze di una copia: insieme quelle con lo stesso seguito, le piu' frequenti davanti."""
        here = np.flatnonzero(self.copy == copy)
        origins, which = np.unique(self._origin[here], return_inverse=True)
        times = np.bincount(which, self._times[here])
        ahead = np.bincount(
            (which[:, None] * self._columns + self._ahead[here]).ravel(), np.repeat(self._times[here], _AHEAD),
            minlength=len(origins) * self._columns,
        ).reshape(len(origins), self._columns)
        ahead[:, self._empty] = 0
        groups: list[tuple[list[int], float, NDArray[np.float64]]] = []
        for at in np.argsort(-times, kind="stable").tolist():
            mine, following = float(times[at]), ahead[at]
            for place, (together, theirs, then) in enumerate(groups):
                if not _never(mine, following, theirs, then) and not _never(theirs, then, mine, following):
                    together.append(int(origins[at]))
                    groups[place] = together, theirs + mine, then + following
                    break
            else:
                groups.append(([int(origins[at])], mine, following))
        return [together for together, _, _ in groups]

    def move(self, copy: int, origins: list[int], new: int) -> set[int]:
        """Le visite a ``copy`` da queste provenienze passano alla copia ``new``. Torna dove si va da li'."""
        moved = np.flatnonzero((self.copy == copy) & np.isin(self._origin, origins))
        self.copy[moved] = new
        after = self._next[moved]
        after = after[after >= 0]
        self._origin[after] = new
        return set(self.copy[after].tolist())


def _never(mine: float, following: NDArray[np.float64], theirs: float, then: NDArray[np.float64]) -> bool:
    """Se un seguito degli altri qui dovrebbe capitare e non capita mai."""
    expected = then * (mine / theirs)
    return bool(((expected >= _EXPECTED) & (following <= _ERRORS * expected)).any())
