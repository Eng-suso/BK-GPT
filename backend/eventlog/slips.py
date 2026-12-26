"""I casi che sembrano la copia sbagliata di un caso molto piu' frequente: un passo tolto, spostato o ripetuto.

Pochi errori sparsi bastano a nascondere un ordine o una scelta: ogni errore aggiunge un passaggio, e sommati superano
la quota dei percorsi rari. Senza quei casi la forma del processo si vede di nuovo. Ma un percorso vero e raro si
somiglia: per questo ``adaptive`` prova anche il disegno che ne viene, e lo tiene solo se distingue meglio.

Togliere i casi rari prima di cercare il disegno e' di Conforti, La Rosa e ter Hofstede (2017); qui conta anche
quanto un caso raro somiglia a uno frequente, perche' da solo il numero toglierebbe ogni processo che varia molto.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from backend.eventlog.discovery import Trace

#: Quante volte piu' frequente e' il caso giusto. Un errore preciso capita a pochi casi su cento di quelli da cui viene.
_MORE_FREQUENT = 10
#: Un caso piu' lungo non e' la copia di uno frequente, e confrontarlo costa il quadrato della lunghezza.
_LONGEST = 200


def without_slips(log: Counter[Trace]) -> Counter[Trace]:
    """I casi che non distano un solo errore da un caso ``_MORE_FREQUENT`` volte piu' frequente."""
    #: Per ogni resto e passo tolto, quante volte capita il piu' frequente dei casi da cui viene.
    usual: Counter[tuple[Trace, str]] = Counter()
    #: Lo stesso, qualunque sia il passo tolto.
    longer: Counter[Trace] = Counter()
    for trace, times in log.items():
        if times >= _MORE_FREQUENT and len(trace) <= _LONGEST:
            for step, rest in _one_less(trace):
                usual[rest, step] = max(times, usual[rest, step])
                longer[rest] = max(times, longer[rest])

    def right(trace: Trace) -> int:
        """Quante volte capita il piu' frequente dei casi da cui questo verrebbe: con un passo in piu', altrove, non ripetuto."""
        if len(trace) > _LONGEST + 1:
            return 0
        found = longer[trace]
        for step, rest in _one_less(trace):
            found = max(found, usual[rest, step], log[rest] if step in rest else 0)
        return found

    return Counter({trace: times for trace, times in log.items() if right(trace) < times * _MORE_FREQUENT})


def _one_less(trace: Trace) -> Iterator[tuple[str, Trace]]:
    return ((step, trace[:at] + trace[at + 1:]) for at, step in enumerate(trace))
