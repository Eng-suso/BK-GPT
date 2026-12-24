"""La stessa attivita' in due punti del processo: si riconosce da cio' che le sta intorno.

Un controllo fatto all'inizio e uno fatto alla fine hanno lo stesso nome nel log. Con un riquadro solo il disegno
deve permettere di tornare dall'uno all'altro, e ammette casi che non succedono mai. Qui le comparse di
un'attivita' si dividono in due gruppi per somiglianza dei passi vicini; ``adaptive`` disegna le due parti come
attivita' diverse e tiene la divisione solo se riconosce meglio i casi tenuti da parte.

L'idea e' il raffinamento delle etichette (Lu, Fahland, van den Biggelaar, van der Aalst, 2016).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from math import log2

import numpy as np
from numpy.typing import NDArray

from backend.eventlog.discovery import Block, Trace

#: Separa il nome dal numero del punto: nessun file puo' contenerlo.
_MARK = "\0"
#: Quanti passi si guardano prima e dopo, e quanto conta ognuno rispetto a quello piu' vicino.
_NEAR, _FADING = 6, 0.6
#: Un punto con meno di questa quota di comparse e' un errore, non un secondo punto.
_RARE = 0.05
#: Quanto il punto deve spiegare sia il passo prima sia quello dopo, fra 0 e 1, e quante attivita' si provano.
_EXPLAINED, _TRIED = 0.35, 6
_ROUNDS = 30

#: Un passo vicino: se viene dopo, e il suo nome.
type _Near = tuple[bool, str]


@dataclass(frozen=True)
class Role:
    """Come si riconosce in quale dei due punti sta una comparsa di ``step``."""

    step: str
    weights: Mapping[_Near, float]
    limit: float

    def second(self, trace: Trace, at: int) -> bool:
        return sum(near * self.weights.get(what, 0.0) for what, near in _around(trace, at).items()) > self.limit

    def apart(self, log: Counter[Trace]) -> Counter[Trace]:
        """Lo stesso log, con un nome diverso per ognuno dei due punti."""
        known: dict[tuple[Trace, int], str] = {}
        renamed: Counter[Trace] = Counter()
        for trace, times in log.items():
            steps = list(trace)
            for at, step in enumerate(trace):
                if step == self.step:
                    window = _window(trace, at)
                    if window not in known:
                        known[window] = f"{step}{_MARK}{int(self.second(*window))}"
                    steps[at] = known[window]
            renamed[tuple(steps)] += times
        return renamed


def together(block: Block) -> Block:
    """Il disegno con i nomi veri: un'attivita' divisa compare in piu' riquadri con lo stesso nome."""
    if block.kind == "step":
        return replace(block, name=block.name.partition(_MARK)[0])
    return replace(block, children=tuple(map(together, block.children)))


def likely_roles(log: Counter[Trace]) -> Iterator[str]:
    """Le attivita' che sembrano stare in due punti, le piu' probabili prima."""
    found = []
    for step in sorted({step for trace in log for step in trace}):
        role = _best_role(log, step)
        if role is not None and role[0] >= _EXPLAINED:
            found.append((role[0], step))
    yield from (step for _, step in sorted(found, reverse=True)[:_TRIED])


def role_of(log: Counter[Trace], step: str) -> Role | None:
    """La divisione delle comparse di ``step`` in due gruppi (k-means), o ``None`` se uno sarebbe quasi vuoto.

    Si parte da due divisioni: la direzione in cui i vicini cambiano di piu', e la prima comparsa contro la seconda
    nei casi che ne hanno due. Vale quella che spiega meglio i passi accanto.
    """
    found = _best_role(log, step)
    return found[1] if found else None


def _best_role(log: Counter[Trace], step: str) -> tuple[float, Role] | None:
    """La divisione di ``role_of`` e quanto spiega i passi accanto."""
    windows: Counter[tuple[Trace, int]] = Counter()
    #: Quante volte ogni tratto e' della prima e della seconda di due comparse.
    order: defaultdict[tuple[Trace, int], list[int]] = defaultdict(lambda: [0, 0])
    for trace, times in log.items():
        places = [at for at, name in enumerate(trace) if name == step]
        for which, at in enumerate(places):
            window = _window(trace, at)
            windows[window] += times
            if len(places) == 2:
                order[window][which] += times
    around = [_around(*window) for window in windows]
    known = {what: at for at, what in enumerate(sorted({what for near in around for what in near}))}
    points = np.zeros((len(around), len(known)))
    for row, near in enumerate(around):
        for what, weight in near.items():
            points[row, known[what]] = weight
    times = np.array(list(windows.values()), float)
    if len(points) < 2:
        return None
    starts = [_widest(points, times)]
    in_order = np.array([order[window] if window in order else (0, 0) for window in windows], float)
    if (in_order.sum(axis=0) >= _RARE * times.sum()).all():
        starts.append(_closer(points, in_order[:, 0], in_order[:, 1]))
    found = [role for start in starts if (role := _role(step, points, times, list(known), start)) is not None]
    judged = [(_explained(role, windows, points @ np.array([role.weights[what] for what in known])), role) for role in found]
    return max(judged, key=lambda one: one[0], default=None)


def _role(
    step: str, points: NDArray[np.float64], times: NDArray[np.float64], known: list[_Near], second: NDArray[np.bool_]
) -> Role | None:
    for _ in range(_ROUNDS):
        if second.all() or not second.any():
            return None
        closer = _closer(points, times * ~second, times * second)
        if (closer == second).all():
            break
        second = closer
    if not _RARE <= times[second].sum() / times.sum() <= 1 - _RARE:
        return None
    one, other = (np.average(points, axis=0, weights=times * group) for group in (~second, second))
    return Role(step, dict(zip(known, (other - one).tolist(), strict=True)), float(other @ other - one @ one) / 2)


def _widest(points: NDArray[np.float64], times: NDArray[np.float64]) -> NDArray[np.bool_]:
    """La divisione lungo la direzione in cui i punti differiscono di piu'."""
    centred = points - np.average(points, axis=0, weights=times)
    second: NDArray[np.bool_] = centred @ np.linalg.eigh((centred * times[:, None]).T @ centred)[1][:, -1] > 0
    return second


def _closer(points: NDArray[np.float64], one: NDArray[np.float64], other: NDArray[np.float64]) -> NDArray[np.bool_]:
    """Vero per i punti piu' vicini al centro del secondo gruppo. ``one`` e ``other``: quanto pesa ogni punto nei due."""
    far = [((points - np.average(points, axis=0, weights=group)) ** 2).sum(axis=1) for group in (one, other)]
    second: NDArray[np.bool_] = far[1] < far[0]
    return second


def _explained(role: Role, windows: Counter[tuple[Trace, int]], scores: NDArray[np.float64]) -> float:
    """Quanta parte del punto si indovina dal solo passo prima e dal solo passo dopo: la piu' piccola delle due."""
    beside: tuple[Counter[tuple[bool, str]], Counter[tuple[bool, str]]] = (Counter(), Counter())
    for ((trace, at), times), second in zip(windows.items(), (scores > role.limit).tolist(), strict=True):
        beside[0][second, trace[at - 1] if at else ""] += times
        beside[1][second, trace[at + 1] if at + 1 < len(trace) else ""] += times
    return min(map(_shared, beside))


def _shared(pairs: Counter[tuple[bool, str]]) -> float:
    """L'informazione in comune fra i due lati delle coppie, in quota di quella del primo."""
    total = pairs.total()
    one: Counter[bool] = Counter()
    other: Counter[str] = Counter()
    for (first, then), times in pairs.items():
        one[first] += times
        other[then] += times
    whole = -sum(times / total * log2(times / total) for times in one.values())
    common = sum(times / total * log2(times * total / one[first] / other[then]) for (first, then), times in pairs.items())
    return common / whole if whole else 0.0


def _window(trace: Trace, at: int) -> tuple[Trace, int]:
    """Il tratto di caso che decide il punto, e dove sta il passo nel tratto."""
    begin = max(0, at - _NEAR)
    return trace[begin:at + _NEAR + 1], at - begin


def _around(trace: Trace, at: int) -> dict[_Near, float]:
    near: dict[_Near, float] = {}
    for distance in range(1, _NEAR + 1):
        weight = _FADING ** (distance - 1)
        near.setdefault((False, trace[at - distance] if at >= distance else ""), weight)
        near.setdefault((True, trace[at + distance] if at + distance < len(trace) else ""), weight)
    return near
