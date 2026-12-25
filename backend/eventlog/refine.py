"""Il disegno finito, ritoccato un pezzo alla volta finche' distingue meglio i casi veri dagli alterati.

Chi ricava i blocchi taglia dall'alto e non torna indietro: un ordine raro ma vero, o un passo che si puo' saltare solo
perche' stava nel ramo sbagliato, restano nel disegno. Le mosse sono quelle di ``touch_up``.

Di ritocchi se ne provano centinaia, e su un esame solo qualcuno passerebbe per fortuna. Percio' gli esami sono due:
i casi tenuti da parte e, per chi li passa, i casi da cui si e' imparato con alterazioni nuove. Un ritocco che permette
altro deve inoltre spiegare una parte notevole dei casi rifiutati: gli errori di registrazione sono sparsi su tutto il
processo, un comportamento vero che manca al disegno si concentra in un punto.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import chain

from backend.eventlog.discovery import Block, tidy
from backend.eventlog.roles import together
from backend.eventlog.touch_up import anywhere, loosened, recounted, reshaped, tightened
from backend.eventlog.trial import Trace, Trial, wider

#: Quanto deve far salire il giudizio sui casi da parte, e quello piu' largo.
_BETTER, _MUCH_BETTER = 0.002, 0.004
#: La parte dei casi rifiutati che un ritocco che allarga deve spiegare, e quante volte quella che gli errori
#: sparsi a caso darebbero a un passo: in un processo di sei passi un errore su sei cade comunque li'.
_EXPLAINS, _BY_CHANCE = 0.15, 2


def refined(block: Block, trial: Trial, log: Counter[Trace]) -> Block:
    """Il disegno dopo i ritocchi. ``log``: i casi con i nomi del disegno, per ricontare i passaggi."""
    wide = wider(trial)
    seen, start = {block}, block
    while True:
        best = None
        drawn = together(block)
        first, most = trial.worth(drawn) + _BETTER, wide.worth(drawn) + _MUCH_BETTER
        refused = Counter({case: times for case, times in wide.cases.items() if not wide.admitted(drawn, {case: 1})})
        needed = max(_EXPLAINS, _BY_CHANCE / len(drawn.steps())) * refused.total()
        admitted = wide.cases.total() - refused.total()
        for candidate, looser in _candidates(block):
            if candidate in seen or not candidate.steps():
                continue
            seen.add(candidate)
            tried = together(candidate)
            # Chi allarga soltanto e non spiega quel che manca si scarta prima di giudicarlo.
            if looser and wide.admitted(tried, refused) < max(needed, 1):
                continue
            if trial.worth(tried, beat=first) <= first or (worth := wide.worth(tried, beat=most)) <= most:
                continue
            gained = wide.admitted(tried, wide.cases) - admitted
            if gained <= 0 or gained >= needed:
                best, most = candidate, worth
        if best is None:
            return block if block is start else recounted(block, log)
        block = best


def _candidates(block: Block) -> Iterator[tuple[Block, bool]]:
    """I disegni a un ritocco da questo, e se permettono soltanto di piu'."""
    changed = anywhere(block, lambda piece: chain(reshaped(piece), tightened(piece)))
    return chain(
        ((tidy(found), True) for found in anywhere(block, loosened)), ((tidy(found), False) for found in changed)
    )
