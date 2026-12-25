"""Dalle tracce di un log alle prove: solo cio' che si e' visto, con quanti casi lo mostrano."""

from __future__ import annotations

from collections import Counter

from backend.behaviour.evidence import Activity, Behaviour, Relation, Trace
from backend.eventlog.discovery import Variants
from backend.process_understanding import ProcessFrequency


def observed(log: Variants) -> Behaviour:
    """Le attivita', chi segue chi e i percorsi interi, ognuno con la sua quota di casi.

    Una coppia mai vista non produce niente: dire che non puo' succedere tocca a chi scopre, non a chi legge.
    """
    cases = sum(log.values())
    seen: Counter[str] = Counter()
    followed: Counter[tuple[str, str]] = Counter()
    for trace, times in log.items():
        seen.update(dict.fromkeys(trace, times))
        followed.update(dict.fromkeys(zip(trace, trace[1:], strict=False), times))

    def share(times: int) -> ProcessFrequency:
        return ProcessFrequency(basis="observed", share=times / cases)

    return Behaviour(
        activities=tuple(
            Activity(ref=step, label=step, origin="observed", standing="confirmed", frequency=share(seen[step])) for step in sorted(seen)
        ),
        relations=tuple(
            Relation(source=before, target=then, kind="next", origin="observed", standing="confirmed", frequency=share(times))
            for (before, then), times in sorted(followed.items())
            if before != then
        ),
        traces=tuple(Trace(steps=trace, complete=True, origin="observed", frequency=share(times)) for trace, times in log.items() if trace),
    )
