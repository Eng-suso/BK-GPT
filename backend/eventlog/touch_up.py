"""Ritocchi di un disegno: lo stesso, con un pezzo solo cambiato.

Chi ricava i blocchi decide un taglio alla volta e non torna indietro. Qui si guarda il disegno finito:
togliere un passo, renderlo facoltativo o ripetibile, mettere due passi vicini insieme invece che in fila.
Chi chiama tiene il ritocco solo se la sua misura migliora.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace

from backend.eventlog.discovery import Block, Trace, project, split_choice, split_order, split_together

_NOTHING = Block("nothing", 0)


def touch_ups(block: Block) -> Iterator[Block]:
    """Ogni disegno a un ritocco da questo. I passaggi vanno ricontati (``recounted``)."""
    kind, children = block.kind, block.children
    if kind != "nothing":
        yield _NOTHING
        if kind != "choice":
            yield Block("choice", block.times, children=(block, _NOTHING))
    if kind == "step":
        yield Block("loop", block.times, children=(block, _NOTHING))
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
    for at, child in enumerate(children):
        for touched in touch_ups(child):
            if touched.kind == "nothing" and kind in ("flow", "loop"):
                continue  # Un nodo vuoto in un percorso: si toglie il percorso, non si svuota.
            yield replace(block, children=(*children[:at], touched, *children[at + 1:]))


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
