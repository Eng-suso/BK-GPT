"""Un event log letto e mappato: anteprima, qualita', abbinamento e KPI.

E' il passaggio che fanno le API di import, tenuto qui senza database ne' HTTP:
le funzioni di ``bpmn_match`` e ``kpi``, in ordine. Un log senza eventi validi non ha KPI (``summary`` assente), non KPI a
zero: il report di qualita' dice perche'.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from backend.eventlog.bpmn_match import MatchReport, ModelElement, apply_confirmed, suggest_matches
from backend.eventlog.kpi import summarize
from backend.eventlog.mapping import QualityReport
from backend.eventlog.model import EventLog
from backend.eventlog.readers import Table

PREVIEW_ROWS = 20


@dataclass(frozen=True, slots=True)
class Preview:
    format: str
    delimiter: str | None
    columns: tuple[str, ...]
    row_count: int
    sample_rows: tuple[tuple[str, ...], ...]
    #: Per un log a oggetti: ogni tipo, quanti oggetti ha e quanti eventi lo riguardano.
    object_types: dict[str, tuple[int, int]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Analysis:
    quality: QualityReport
    matches: MatchReport
    # Le stesse regole dell'abbinamento delle attivita', sulle risorse: nomi
    # identici in automatico, il resto lo decide il consulente.
    resource_matches: MatchReport
    events_without_resource: int
    # I KPI con lo stesso calcolo dei run simulati; None se nessun evento e' valido.
    summary: dict[str, Any] | None


def preview(table: Table, rows: int = PREVIEW_ROWS, offset: int = 0) -> Preview:
    return Preview(
        format=table.format,
        delimiter=table.delimiter,
        columns=table.header,
        row_count=len(table.rows),
        sample_rows=table.rows[offset:offset + rows],
        object_types=table.linked.counts if table.linked else {},
    )


def analyze(
    log: EventLog,
    quality: QualityReport,
    elements: list[ModelElement],
    *,
    resources: list[ModelElement] | None = None,
    confirmed_matches: dict[str, str | None] | None = None,
    confirmed_resource_matches: dict[str, str | None] | None = None,
) -> Analysis:
    """Abbina attivita' e risorse del log al modello e ne calcola i KPI.

    Con ``confirmed_matches`` vale la decisione del consulente (attivita' ->
    elemento, ``None`` per ignorarla); senza, il suggerimento per nomi identici.
    ``confirmed_resource_matches`` fa lo stesso per le risorse (persona o utente
    del log -> pool o lane del modello). I KPI per elemento usano l'abbinamento
    delle attivita' risultante.

    Raises:
        ValueError: l'abbinamento cita elementi o risorse che il modello non ha.
    """
    matches = _match(Counter(event.activity for event in log.events), elements, confirmed_matches, repeated=True)
    resource_matches = _match(
        Counter(event.resource for event in log.events if event.resource),
        resources or [],
        confirmed_resource_matches,
    )
    summary = summarize(log, matches.mapping()) if log.events else None
    return Analysis(
        quality=quality,
        matches=matches,
        resource_matches=resource_matches,
        events_without_resource=sum(1 for event in log.events if not event.resource),
        summary=summary,
    )


def _match(
    counts: Counter[str], targets: list[ModelElement], confirmed: dict[str, str | None] | None, *, repeated: bool = False
) -> MatchReport:
    if confirmed is not None:
        return apply_confirmed(counts, targets, confirmed)
    return suggest_matches(counts, targets, repeated=repeated)
