"""Le domande che si fanno a un event log gia' letto (``workbench``).

Funzioni di modulo con argomenti semplici: per i file grandi girano nel processo
a parte, che non ha ne' database ne' tenant.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from backend.eventlog import (
    alignment,
    analysis,
    comparisons,
    conformance,
    diagnostics,
    documents,
    habits,
    lifecycles,
    links,
    measured,
    object_rules,
    ocel_writing,
    reference,
    rules,
    split,
    timings,
)
from backend.eventlog.anomalies import anomalies
from backend.eventlog.associations import associations
from backend.eventlog.changes import changes, compare_periods
from backend.eventlog.drawing import Drawing
from backend.eventlog.export import Exported
from backend.eventlog.kpi import summarize
from backend.eventlog.mapping import apply_mapping
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.performance import delays, performance
from backend.eventlog.performers import performers
from backend.eventlog.periods import cases_started
from backend.eventlog.validation import validate
from backend.eventlog.workbench import Prepared

__all__ = ["anomalies", "associations", "changes", "compare_periods", "delays", "performance", "performers"]


def preview(prepared: Prepared, *, rows: int = analysis.PREVIEW_ROWS, offset: int = 0) -> analysis.Preview:
    return analysis.preview(prepared.table, rows=rows, offset=offset)


def analyze(prepared: Prepared, **choices: Any) -> analysis.Analysis:
    log, _, quality = prepared.mapped()
    return analysis.analyze(log, quality, **choices)


def export_ocel(prepared: Prepared, *, format: ocel_writing.OcelFormat) -> Exported:
    if prepared.table.linked is not None:
        return ocel_writing.write(prepared.table.linked.source, format)
    log, mapping, _ = prepared.mapped()
    return ocel_writing.write(ocel_writing.from_table(log, prepared.table, mapping), format)


def compare(prepared: Prepared, **choices: Any) -> comparisons.Comparison:
    log, mapping, _ = prepared.mapped()
    return comparisons.compare_groups(log, prepared.table, mapping, **choices)


def diagnose(prepared: Prepared, **choices: Any) -> diagnostics.Diagnostics:
    log, mapping, _ = prepared.mapped()
    return diagnostics.diagnose(log, prepared.table, mapping, **choices)


def measure_times(prepared: Prepared, **choices: Any) -> timings.Timings:
    log, mapping, _ = prepared.mapped()
    return timings.measure_times(log, prepared.table, mapping, **choices)


def reference_model(prepared: Prepared, *, matches: dict[str, str | None]) -> Drawing:
    log, _, _ = prepared.mapped()
    return reference.reference_model(log, matches)


def hidden_steps(prepared: Prepared, *, named: dict[str, str], known: frozenset[str], shown: frozenset[str]) -> tuple[reference.HiddenStep, ...]:
    log, _, _ = prepared.mapped()
    paths = Counter(tuple(named.get(step, step) for step in path) for paths in log.paths().values() for path in paths)
    return reference.hidden_steps(paths, known, shown)


def replay(prepared: Prepared, *, bpmn_xml: str, matches: dict[str, str | None]) -> conformance.ConformanceResult:
    log, _, _ = prepared.mapped()
    return conformance.check_conformance(log, bpmn_xml, matches)


def count_corrections(
    prepared: Prepared, *, bpmn_xml: str, matches: dict[str, str | None], usual: habits.Habits | None
) -> alignment.CaseCorrections:
    log, _, _ = prepared.mapped()
    return alignment.corrections_by_case(log, bpmn_xml, matches, habits=usual)


def learn_habits(prepared: Prepared, *, bpmn_xml: str, matches: dict[str, str | None]) -> habits.Habits:
    log, _, _ = prepared.mapped()
    paths = Counter(path for paths in log.paths().values() for path in paths)
    named: Counter[tuple[str, ...]] = Counter()
    for path, cases in paths.items():
        named[alignment.on_drawing(path, matches)] += cases
    return habits.learn(named, drawing=alignment.drawn_blocks(bpmn_xml, matches))


def measure(prepared: Prepared, **choices: Any) -> list[measured.Measured]:
    log, mapping, quality = prepared.mapped()
    return measured.measure(
        log, timezone=mapping.timestamps.timezone, since=quality.usual_start, until=quality.usual_end, **choices)


def check_rules(prepared: Prepared, **choices: Any) -> rules.RulesReport:
    return object_rules.check(prepared, **choices)


def rule_cases(prepared: Prepared, **choices: Any) -> tuple[int, list[rules.CaseVerdict]]:
    return object_rules.cases(prepared, **choices)


def rule_words(prepared: Prepared) -> tuple[list[str], tuple[rules.ColumnChoice, ...], tuple[object_rules.ObjectWords, ...]]:
    """I passi e le colonne con cui si puo' scrivere una regola, del caso e di ogni tipo di oggetto."""
    log, mapping, _ = prepared.mapped()
    return log.activities(), rules.condition_columns(log, prepared.table, mapping), object_rules.words(prepared)


def match_documents(prepared: Prepared, **choices: Any) -> documents.DocumentsReport:
    log, mapping, _ = prepared.mapped()
    return documents.match_documents(log, prepared.table, mapping, **choices)


def document_cases(prepared: Prepared, **choices: Any) -> tuple[int, list[documents.FoundCase]]:
    log, mapping, _ = prepared.mapped()
    return documents.document_cases(log, prepared.table, mapping, **choices)


def read_codes(prepared: Prepared, **choices: Any) -> links.LogCodes:
    log, mapping, _ = prepared.mapped()
    return links.read_codes(log, prepared.table, mapping, **choices)


def split_groups(prepared: Prepared, **choices: Any) -> split.Split:
    log, mapping, _ = prepared.mapped()
    return split.split_groups(log, prepared.table, mapping, **choices)


def cut_out(prepared: Prepared, **choices: Any) -> split.Part:
    log, mapping, _ = prepared.mapped()
    return split.cut_out(log, prepared.table, mapping, **choices)


@dataclass(frozen=True, slots=True)
class OpenedCase:
    events: tuple[CanonicalEvent, ...]
    #: Le altre colonne del file, evento per evento.
    details: tuple[dict[str, str], ...]


def open_case(prepared: Prepared, *, case_id: str, object_type: str | None = None) -> OpenedCase | None:
    """Tutto quello che il file dice di un caso, o di un oggetto di un altro tipo, in ordine di tempo."""
    log, mapping, _ = prepared.mapped()
    if object_type is not None and object_type != mapping.case_type():
        try:
            mapping = lifecycles.seen_from(mapping, prepared.table, object_type)
        except UnknownObjectType:
            return None
        log, _ = apply_mapping(prepared.table, mapping)
    events = log.cases().get(case_id)
    if events is None:
        return None
    shown = mapping.structure() | {mapping.resource}
    rest = [(position, name) for position, name in enumerate(prepared.table.header) if name not in shown]
    return OpenedCase(tuple(events), tuple(
        {name: value for position, name in rest if (value := prepared.table.cell(event, position))}
        for event in events
    ))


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
