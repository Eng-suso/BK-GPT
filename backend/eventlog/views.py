"""Il disegno che si legge: il modello di riferimento, semplificato.

Dal log si ricava un modello solo (``adaptive``): e' quello che dice se un caso e' normale. Ha pero' anche i passi rari
e le strade di pochi casi, e un foglio con tutto non si legge. Le viste non lo riscoprono: gli tolgono qualcosa.

- un passo **nascosto** sparisce, e quelli che gli stanno intorno restano collegati;
- una **strada** presa da pochi sparisce: un'opzione di una scelta, un ritorno, un passaggio di un percorso;
- i riquadri che il modello ripete per ricordare da dove si arriva diventano uno, a meno che il disegno resti piccolo;
- due rami insieme che si fanno quasi sempre nello stesso ordine si leggono in fila (``ordered``), e i pezzi che si
  saltano insieme sono uno (``skipped``).

Nessuna aggiunge niente. Percio' ogni strada della vista e' una strada del modello senza i passi nascosti: i due non si
possono contraddire, e un passo della vista e' lo stesso passo del modello.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import replace
from typing import Literal

from backend.eventlog.balance import best_balanced, size
from backend.eventlog.discovery import Block, Trace, tidy
from backend.eventlog.ordered import in_usual_order
from backend.eventlog.skipped import skipped_together
from backend.eventlog.touch_up import joined

#: Un foglio con piu' passi non si legge.
MAX_SHOWN = 60
#: «Essenziale»: i passi di almeno questa quota di casi, e le strade prese almeno questa parte di quella piu' battuta.
_ESSENTIAL_STEPS, _ESSENTIAL_WAYS = 0.10, 0.40
#: Oltre 50 elementi un modello si legge male (Mendling, Reijers e van der Aalst, 2010): un passo ripetuto non vale tanto.
_READABLE = 50
#: «Equilibrato»: le stesse due quote, scelte sul log.
_STEPS = (0.0, 0.03, 0.05, 0.10, 0.20)
_WAYS = (0.0, 0.02, 0.05, 0.12, 0.20, 0.30)

_Link = tuple[int | None, int | None]


def view_of(model: Block, log: Counter[Trace], detail: Literal["essential", "balanced"]) -> Block:
    """La vista di ``model`` a quel livello. ``log``: i casi da cui viene."""
    if detail == "essential":
        return in_usual_order(simplified(model, _seldom(log, _ESSENTIAL_STEPS), _ESSENTIAL_WAYS), log)
    cuts = [(hidden, rare) for hidden in dict.fromkeys(_seldom(log, share) for share in _STEPS) for rare in _WAYS]
    plain = [simplified(model, *cut) for cut in cuts]
    plain += [view for cut in cuts if size(view := simplified(model, *cut, once=False)) <= _READABLE]
    return best_balanced([shape for view in plain for shape in (view, in_usual_order(skipped_together(view, log), log))], log)


def simplified(model: Block, hidden: Collection[str], rare: float, *, once: bool = True) -> Block:
    """Il modello senza i passi ``hidden`` e senza le strade sotto ``rare`` volte la piu' battuta accanto; mai vuoto, se resta un passo.

    ``once``: i riquadri uguali di un percorso diventano uno.
    """
    shown = tidy(_seen(model, hidden, rare, once))
    return shown if shown.steps() or not rare else simplified(model, hidden, 0.0, once=once)


def _seldom(log: Counter[Trace], share: float) -> frozenset[str]:
    """I passi di meno casi di ``share``, e quelli che non starebbero sul foglio. Il piu' frequente resta sempre."""
    having: Counter[str] = Counter()
    for trace, times in log.items():
        having.update(dict.fromkeys(trace, times))
    ordered = sorted(having, key=lambda step: (-having[step], step))
    return frozenset(step for at, step in enumerate(ordered) if at and (at >= MAX_SHOWN or having[step] < share * log.total()))


def _seen(block: Block, hidden: Collection[str], rare: float, once: bool) -> Block:
    if block.kind == "step":
        return Block("nothing", block.times) if block.name in hidden else block
    children = tuple(tidy(_seen(child, hidden, rare, once)) for child in block.children)
    if block.kind == "choice":
        most = max(child.times for child in block.children)
        return replace(block, children=tuple(
            seen for seen, child in zip(children, block.children, strict=True) if child.times >= rare * most
        ))
    if block.kind == "loop":
        return _loop(block, *children, returns=children[1].times >= max(rare * block.times, 1))
    if block.kind == "flow":
        return _route(block, children, rare, once)
    return replace(block, children=children)


def _loop(block: Block, body: Block, redo: Block, *, returns: bool) -> Block:
    if body.kind != "nothing":
        return replace(block, children=(body, redo)) if returns else body
    if redo.kind == "nothing" or not returns:
        return Block("nothing", block.times)
    # Di quello che si faceva resta solo cio' che si fa prima di rifarlo: zero volte o piu'.
    again = Block("loop", redo.times, children=(redo, Block("nothing", 0)))
    return Block("choice", block.times, children=(again, Block("nothing", block.times)))


def _route(block: Block, children: tuple[Block, ...], rare: float, once: bool) -> Block:
    """Un percorso senza i nodi rimasti vuoti - chi veniva prima arriva a chi veniva dopo - e senza i passaggi rari."""
    links: Counter[_Link] = Counter({(begin, end): times for begin, end, times in block.links})
    for empty in (at for at, child in enumerate(children) if child.kind == "nothing"):
        into = {begin: times for (begin, end), times in links.items() if end == empty != begin}
        out = {end: times for (begin, end), times in links.items() if begin == empty != end}
        links = Counter({link: times for link, times in links.items() if empty not in link})
        leaving = sum(out.values())
        for begin, times in into.items():
            for end, after in out.items():
                links[begin, end] += max(round(times * after / leaving), 1)
    if once:
        links, children = _folded(links, children)
    nodes = [at for at, child in enumerate(children) if child.kind != "nothing"]
    skipped = links.pop((None, None), 0)
    if not nodes:
        return Block("nothing", block.times)
    place: dict[int | None, int | None] = {None: None} | {at: new for new, at in enumerate(nodes)}
    ways = _well_used(Counter({(place[begin], place[end]): times for (begin, end), times in links.items()}), len(nodes), rare)
    route = replace(block, children=tuple(children[at] for at in nodes), links=tuple((*link, times) for link, times in sorted(ways.items(), key=_by_place)))
    if len(nodes) == 1:
        only, again = route.children[0], ways.get((0, 0), 0)
        route = Block("loop", only.times, children=(only, Block("nothing", again))) if again else only
    if skipped < max(rare * (block.times - skipped), 1):
        return route
    return Block("choice", block.times, children=(route, Block("nothing", skipped)))


def _folded(links: Counter[_Link], children: tuple[Block, ...]) -> tuple[Counter[_Link], tuple[Block, ...]]:
    """Un riquadro solo per i nodi con gli stessi passi: il modello li tiene distinti per ricordare da dove si arriva."""
    first: dict[Block, int] = {}
    place: dict[int | None, int | None] = {None: None}
    for at, child in enumerate(children):
        place[at] = first.setdefault(_shape(child), at) if child.kind != "nothing" else at
    merged: Counter[_Link] = Counter()
    for (begin, end), times in links.items():
        merged[place[begin], place[end]] += times
    return merged, tuple(
        replace(child, times=sum(other.times for same, other in enumerate(children) if place[same] == at)) if place[at] == at
        else Block("nothing", 0) for at, child in enumerate(children)
    )


def _shape(block: Block) -> Block:
    return replace(block, times=0, children=tuple(map(_shape, block.children)), links=tuple((begin, end, 0) for begin, end, _ in block.links))


def _by_place(way: tuple[_Link, int]) -> tuple[int, int]:
    (begin, end), _ = way
    return -1 if begin is None else begin, -1 if end is None else end


def _well_used(ways: Counter[_Link], nodes: int, rare: float) -> Counter[_Link]:
    """I passaggi senza i piu' rari fra quelli che partono dallo stesso nodo, finche' ogni nodo resta raggiungibile."""
    most: Counter[int | None] = Counter()
    for (begin, _), times in ways.items():
        most[begin] = max(most[begin], times)
    for link in sorted(ways, key=lambda link: (ways[link], _by_place((link, 0)))):
        rest = [other for other in ways if other != link]
        if ways[link] < rare * most[link[0]] and joined(rest, nodes):
            del ways[link]
    return ways
