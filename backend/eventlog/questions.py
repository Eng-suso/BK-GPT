"""Le domande che si fanno a un event log gia' letto (``workbench``).

Funzioni di modulo con argomenti semplici: per i file grandi girano nel processo
a parte, che non ha ne' database ne' tenant.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from backend.eventlog import analysis, comparisons, conformance
from backend.eventlog.kpi import summarize
from backend.eventlog.model import EventLog
from backend.eventlog.periods import cases_started
from backend.eventlog.validation import validate
from backend.eventlog.workbench import Prepared


def preview(prepared: Prepared, *, rows: int = analysis.PREVIEW_ROWS, offset: int = 0) -> analysis.Preview:
    return analysis.preview(prepared.table, rows=rows, offset=offset)


def analyze(prepared: Prepared, **choices: Any) -> analysis.Analysis:
    log, _, quality = prepared.mapped()
    return analysis.analyze(log, quality, **choices)


def compare(prepared: Prepared, **choices: Any) -> comparisons.Comparison:
    log, mapping, _ = prepared.mapped()
    return comparisons.compare_groups(log, prepared.table, mapping, **choices)


def replay(prepared: Prepared, *, bpmn_xml: str, matches: dict[str, str | None]) -> conformance.ConformanceResult:
    log, _, _ = prepared.mapped()
    return conformance.check_conformance(log, bpmn_xml, matches)


def period(prepared: Prepared, *, since: date | None, before: date | None) -> tuple[int, dict | None]:
    """Quanti casi sono iniziati nel periodo, e i loro KPI."""
    log, _, _ = prepared.mapped()
    chosen = cases_started(log, since=since, before=before)
    return len(chosen.cases()), summarize(chosen) if chosen.events else None


@dataclass(frozen=True, slots=True)
class Fidelity:
    result: dict
    initial_activities: list[str]


def fidelity(prepared: Prepared, *, labels: dict[str, str], replicas: list[tuple[int, EventLog]]) -> Fidelity:
    """Il log reale, con le attivita' chiamate come nel modello, contro le repliche simulate."""
    log, _, _ = prepared.mapped()
    real = EventLog(
        origin="real",
        events=tuple(replace(event, activity=labels.get(event.activity, event.activity)) for event in log.events),
        source_name=log.source_name,
    )
    return Fidelity(
        result=validate(real, replicas),
        initial_activities=sorted({events[0].activity for events in real.cases().values() if events}),
    )
