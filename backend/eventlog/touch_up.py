"""Ritocchi di un disegno: lo stesso, con un pezzo solo cambiato.

Chi ricava i blocchi decide un taglio alla volta e non torna indietro. Qui si guarda il disegno finito:
togliere un passo, renderlo facoltativo o ripetibile, mettere due passi vicini insieme invece che in fila.
Chi chiama tiene il ritocco solo se la sua misura migliora.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import chain, pairwise

from backend.eventlog.discovery import Block, Trace, project, split_choice, split_order, split_together

_NOTHING = Block("nothing", 0)


def touch_ups(block: Block) -> Iterator[Block]:
    """Ogni disegno a un ritocco da questo. I passaggi vanno ricontati (``recounted``)."""
    return anywhere(block, lambda piece: chain(_removed(piece), loosened(piece), reshaped(piece)))


def anywhere(block: Block, changes: Callable[[Block], Iterable[Block]]) -> Iterator[Block]:
    """Il disegno con un pezzo cambiato, il blocco intero o uno dentro."""
    yield from changes(block)
    for at, child in enumerate(block.children):
        for touched in anywhere(child, changes):
            if touched.kind == "nothing" and block.kind in ("flow", "loop"):
                continue  # Un nodo vuoto in un percorso: si toglie il percorso, non si svuota.
            yield replace(block, children=(*block.children[:at], touched, *block.children[at + 1:]))


def _removed(block: Block) -> Iterator[Block]:
    if block.kind != "nothing":
        yield _NOTHING


def loosened(block: Block) -> Iterator[Block]:
    """Lo stesso pezzo facoltativo o ripetibile: permette tutto quello che permetteva prima, e altro."""
    if block.kind not in ("nothing", "choice"):
        yield Block("choice", block.times, children=(block, _NOTHING))
    if block.kind == "step":
        yield Block("loop", block.times, children=(block, _NOTHING))


def reshaped(block: Block) -> Iterator[Block]:
    """Un ciclo fatto una volta sola, due pezzi in un altro ordine o insieme, un passaggio in meno."""
    kind, children = block.kind, block.children
    if kind == "loop":
        yield children[0]
    if kind == "sequence":
        for at in range(len(children) - 1):
            before, (one, other), after = children[:at], children[at:at + 2], children[at + 2:]
            yield replace(block, children=(*before, Block("parallel", block.times, children=(one, other)), *after))
            yield replace(block, children=(*before, other, one, *after))
    if kind == "parallel":
        yield replace(block, kind="sequence")
        yield replace(block, kind="sequence", children=children[::-1])
    if kind == "flow":
        for at in range(len(block.links)):
            links = block.links[:at] + block.links[at + 1:]
            if _joined(links, len(children)):
                yield replace(block, links=links)


def tightened(block: Block) -> Iterator[Block]:
    """Una scelta che non si puo' piu' saltare; un pezzo in fila a un parallelo che entra in uno dei suoi rami."""
    children = block.children
    if block.kind == "choice" and any(child.kind == "nothing" for child in children):
        yield replace(block, children=tuple(child for child in children if child.kind != "nothing"))
    if block.kind != "sequence":
        return
    for at, (one, other) in enumerate(pairwise(children)):
        for wide, moved in ((one, other), (other, one)):
            if wide.kind != "parallel":
                continue
            for place, branch in enumerate(wide.children):
                inside = replace(block, children=(branch, moved) if wide is one else (moved, branch))
                joined = replace(wide, children=(*wide.children[:place], inside, *wide.children[place + 1:]))
                yield replace(block, children=(*children[:at], joined, *children[at + 2:]))


def _joined(links: Sequence[tuple[int | None, int | None, int]], nodes: int) -> bool:
    """Se da ogni nodo si arriva dall'inizio e si va alla fine: altrimenti resterebbe un'attivita' scollegata."""
    onward = [(begin, end) for begin, end, _ in links]
    return all(
        len(_met(ways)) == nodes for ways in (onward, [(end, begin) for begin, end in onward])
    )


def _met(ways: list[tuple[int | None, int | None]]) -> set[int]:
    found: set[int] = set()
    pending: list[int | None] = [None]
    while pending:
        at = pending.pop()
        reached = {end for begin, end in ways if begin == at and end is not None} - found
        found |= reached
        pending.extend(reached)
    return found


def recounted(block: Block, log: Counter[Trace]) -> Block:
    """Lo stesso disegno con i passaggi del log: sono le percentuali scritte sulle strade."""
    log = project(log, frozenset(block.steps()))
    if block.kind == "choice":
        some = [child for child in block.children if child.kind != "nothing"]
        done = Counter({trace: times for trace, times in log.items() if trace})
        parts = iter(split_choice(done, [frozenset(child.steps()) for child in some]))
        children = [
            replace(child, times=log.total() - done.total()) if child.kind == "nothing" else recounted(child, next(parts))
            for child in block.children
        ]
    elif block.kind in ("sequence", "parallel"):
        split = split_order if block.kind == "sequence" else split_together
        children = [
            recounted(child, part)
            for child, part in zip(block.children, split(log, [frozenset(child.steps()) for child in block.children]), strict=True)
        ]
    elif block.kind == "loop" and block.children[0].kind == "step" and block.children[1].kind == "nothing":
        done_times = sum(len(trace) * times for trace, times in log.items())
        again = done_times - sum(times for trace, times in log.items() if trace)
        children = [replace(block.children[0], times=done_times), replace(block.children[1], times=again)]
    else:
        # Gli altri giri e i percorsi non si ritoccano dentro i conti: tengono quelli di chi li ha ricavati.
        return replace(block, times=log.total()) if block.kind in ("step", "nothing") else block
    return replace(block, times=log.total(), children=tuple(children))
