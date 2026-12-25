"""Le righe del ciclo di vita di un'attivita' ricomposte in esecuzioni.

I valori sono quelli dello standard XES (``schedule``, ``start``, ``suspend``, ``ate_abort``...) e gli
equivalenti piu' comuni; ogni altro valore ha il significato che gli da' il consulente. Un'esecuzione conta
quando e' completata: quelle interrotte, annullate o ancora aperte restano fuori e il report le conta.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from backend.eventlog.objects import ObjectEvent, ObjectRef

Phase = Literal["schedule", "assign", "start", "suspend", "resume", "complete", "abort", "cancel", "ignore"]
Problem = Literal["unpaired_start", "never_started", "interrupted", "cancelled", "out_of_sequence"]

_WORDS: dict[Phase, tuple[str, ...]] = {
    "schedule": ("schedule", "scheduled", "pianificato", "pianificata"),
    "assign": ("assign", "assigned", "reassign", "reassigned", "assegnato", "assegnata"),
    "start": ("start", "begin", "started", "inizio", "avvio"),
    "suspend": ("suspend", "suspended", "sospeso", "sospesa", "sospensione"),
    "resume": ("resume", "resumed", "ripreso", "ripresa"),
    # Una riga senza valore e' un evento qualunque: qualcosa e' accaduto.
    "complete": ("complete", "completed", "end", "fine", "completato", ""),
    "abort": ("ate_abort", "pi_abort", "abort", "aborted", "interrotto", "interrotta"),
    "cancel": ("withdraw", "withdrawn", "autoskip", "manualskip", "annullato", "annullata"),
}
_STANDARD = {word: phase for phase, words in _WORDS.items() for word in words}


@dataclass(frozen=True, slots=True)
class LifecycleState:
    """Un valore trovato nella colonna; ``phase`` manca se nessuno gli ha dato un significato."""

    value: str
    rows: int
    phase: Phase | None


def phase_of(value: str, chosen: Mapping[str, Phase]) -> Phase | None:
    return chosen.get(value) or _STANDARD.get(value.lower())


@dataclass(slots=True)
class _Run:
    """Un'esecuzione aperta: pianificata, avviata o tutte e due."""

    #: Gli oggetti di cui e', quando i loro percorsi si distinguono; vuoto finche' nessuna riga li dice.
    apart: tuple[ObjectRef, ...] = ()
    scheduled: ObjectEvent | None = None
    start: ObjectEvent | None = None
    paused_at: datetime | None = None
    pauses: list[tuple[datetime, datetime]] = field(default_factory=list)

    def resume(self, at: datetime) -> None:
        if self.paused_at is not None:
            self.pauses.append((self.paused_at, at))
            self.paused_at = None

    def completed_by(self, event: ObjectEvent) -> ObjectEvent:
        """Il completamento con i tempi delle righe precedenti, e i dati che solo quelle avevano."""
        self.resume(event.end)
        for earlier in (self.start, self.scheduled):
            if earlier is not None:
                event = _joined(event, earlier)
        return event._replace(
            start=self.start.end if self.start else None,
            enabled=event.enabled or (self.scheduled.end if self.scheduled else None),
            pauses=tuple(self.pauses),
        )


def _joined(event: ObjectEvent, earlier: ObjectEvent) -> ObjectEvent:
    return event._replace(
        objects=event.objects if event.objects == earlier.objects else tuple(dict.fromkeys(event.objects + earlier.objects)),
        enabled=event.enabled or earlier.enabled,
        resource=event.resource or earlier.resource,
        role=event.role or earlier.role,
        cost=event.cost if event.cost is not None else earlier.cost,
        attributes={**earlier.attributes, **event.attributes},
    )


def executions(
    rows: Sequence[ObjectEvent], phases: Sequence[Phase], problem: Callable[[Problem, int], None], *, by_case: bool,
    separate: str | None = None,
) -> list[ObjectEvent]:
    """Le esecuzioni completate, per caso e attivita' nell'ordine del tempo.

    Fra piu' esecuzioni aperte insieme si chiude la piu' vecchia: il log non dice quale. Senza ``by_case`` il file
    elenca lui gli oggetti di ogni evento: le righe di un'esecuzione devono riguardare gli stessi. Con ``separate``
    nemmeno due oggetti diversi di quel tipo hanno la stessa esecuzione; una riga che non dice quale va con ognuno.
    """
    opened: dict[tuple, list[_Run]] = defaultdict(list)
    announced: set[tuple] = set()
    found: list[ObjectEvent] = []
    for event, phase in sorted(zip(rows, phases, strict=True), key=lambda item: (item[0].end, item[0].source_row)):
        # Il caso e' sempre il primo; gli altri oggetti possono comparire solo alla fine.
        apart = tuple([one.object for one in event.objects if one.object.type == separate]) if separate else ()
        key = (event.objects[0] if by_case else event.objects, event.activity)
        runs = opened[key]
        if apart:
            # Prima quelle che dicono proprio questo oggetto.
            runs = sorted((run for run in runs if run.apart in ((), apart)), key=lambda run: not run.apart)
        waiting = next((run for run in runs if run.start is None), None)
        started = next((run for run in runs if run.start is not None), None)
        if phase == "schedule":
            announced.add(key)
            opened[key].append(_Run(apart, scheduled=event))
        elif phase == "start":
            if waiting is not None:
                waiting.start, waiting.apart = event, waiting.apart or apart
            elif started is not None and key in announced:
                # Ogni esecuzione e' stata annunciata: un altro inizio riprende quella in corso.
                started.resume(event.end)
            else:
                opened[key].append(_Run(apart, start=event))
        elif phase == "suspend":
            running = next((run for run in runs if run.start is not None and run.paused_at is None), None)
            if running is not None:
                running.paused_at = event.end
            elif started is None:
                problem("out_of_sequence", event.source_row)
        elif phase == "resume":
            paused = next((run for run in runs if run.paused_at is not None), None)
            if paused is not None:
                paused.resume(event.end)
            elif started is None:
                problem("out_of_sequence", event.source_row)
        elif phase in ("complete", "abort", "cancel"):
            run = (waiting or started) if phase == "cancel" else (started or waiting)
            if run is not None:
                opened[key].remove(run)
            if phase == "complete":
                found.append(run.completed_by(event) if run else event)
            elif run is not None and run.start is not None:
                problem("interrupted", event.source_row)
            else:
                problem("cancelled", event.source_row)
    for runs in opened.values():
        for run in runs:
            if run.start is not None:
                problem("unpaired_start", run.start.source_row)
            elif run.scheduled is not None:
                problem("never_started", run.scheduled.source_row)
    return found
