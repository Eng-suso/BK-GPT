"""Cambiamenti, periodi ed esecutori di un log, con le scelte salvate sul processo."""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.eventlog import questions, workbench
from backend.eventlog.comparisons import Spread
from backend.eventlog.compliance import rules_of
from backend.eventlog.performers import Performers
from backend.eventlog.service import mapped_log
from backend.schemas.changes import (
    EventLogChangesResponse,
    EventLogPerformersResponse,
    EventLogPeriodsResponse,
    HandoverResponse,
    KindWorkResponse,
    PerformerActivityResponse,
    PerformerPeriodResponse,
    PerformerValueResponse,
)
from backend.schemas.compliance import SavedPerformers
from backend.schemas.eventlog import ComparisonSpreadResponse


def changes(event_log_id: str, *, object_type: str | None) -> EventLogChangesResponse:
    """Quando e che cosa cambia (``changes.changes``).

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownObjectType: il log non ha oggetti di quel tipo.
        ValueError: il log non e' mappato.
    """
    return EventLogChangesResponse.model_validate(_ask(event_log_id, questions.changes, object_type=object_type))


def periods(
    event_log_id: str, *, object_type: str | None, first: tuple[date | None, date | None], second: tuple[date | None, date | None],
) -> EventLogPeriodsResponse:
    """Due periodi a confronto (``changes.compare_periods``). Raises: come ``changes``, e ``TooFewObjects``."""
    return EventLogPeriodsResponse.model_validate(_ask(event_log_id, questions.compare_periods, object_type=object_type, first=first, second=second))


def _ask(event_log_id: str, question: Any, **choices: Any) -> Any:
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    return workbench.run(
        file, mapping, question, closed_by=tuple(saved.closed_by), endings=saved.endings, performers=_chosen(saved.performers), **choices,
    )


def performers(event_log_id: str, *, column: str | None = None) -> EventLogPerformersResponse:
    """Il lavoro per tipo di esecutore (``performers.performers``). ``column`` prova una colonna diversa da quella salvata.

    Raises: come ``changes``; ``UnknownChoice`` se il log non ha la colonna.
    """
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id).performers
    known = column is None or column == (saved.column or mapping.resource)
    found = workbench.run(file, mapping, questions.performers, chosen=_chosen(saved) if known else Performers(column), saved=column is None)
    return EventLogPerformersResponse(
        column=found.column,
        resource=found.column is not None and found.column == mapping.resource,
        saved=saved.kinds if found.column == (saved.column or mapping.resource) else {},
        columns=list(found.columns),
        values=[PerformerValueResponse.model_validate(one) for one in found.values],
        other_values=found.other_values,
        events=found.events,
        kinds=[
            KindWorkResponse(
                who=one.who, events=one.events, performers=one.performers,
                activities=[PerformerActivityResponse(activity=activity, events=events) for activity, events in one.activities],
                waiting=_spread(one.waiting), processing=_spread(one.processing),
            )
            for one in found.kinds
        ],
        handovers=[HandoverResponse.model_validate(one) for one in found.handovers],
        step=found.step,
        periods=[PerformerPeriodResponse.model_validate(one) for one in found.periods],
        outside=found.outside,
    )


def _chosen(saved: SavedPerformers) -> Performers:
    return Performers(saved.column, saved.kinds)


def _spread(one: Spread | None) -> ComparisonSpreadResponse | None:
    return ComparisonSpreadResponse.model_validate(one) if one else None
