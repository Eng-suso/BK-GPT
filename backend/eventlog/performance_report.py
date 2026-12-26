"""I tempi di un log con le scelte salvate sul processo: conclusioni di ogni oggetto e orario di lavoro."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from backend.eventlog import questions, workbench
from backend.eventlog.compliance import rules_of
from backend.eventlog.performance import TypeTimes
from backend.eventlog.service import mapped_log
from backend.schemas.compliance import RuleEndingResponse
from backend.schemas.performance import (
    EventLogDelaysResponse,
    EventLogPerformanceResponse,
    FlowPeriodResponse,
    MeetingResponse,
    ObjectFlowResponse,
    ObjectTimesResponse,
    ResourceTimesResponse,
    WorkResponse,
)


def performance(event_log_id: str, *, types: Sequence[str] = ()) -> EventLogPerformanceResponse:
    """I tempi del log (``performance.performance``).

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownObjectType: il log non ha oggetti di un tipo di ``types``.
        ValueError: il log non e' mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    found = workbench.run(
        file, mapping, questions.performance, closed_by=tuple(saved.closed_by), endings=saved.endings, types=tuple(types),
        hours=saved.hours.windows() if saved.hours else (),
    )
    return EventLogPerformanceResponse(
        types=[_times(one) for one in found.types],
        always=list(found.always),
        choices=list(found.choices),
        step=found.step,
        flow=[ObjectFlowResponse(name=name, periods=[FlowPeriodResponse.model_validate(one) for one in flow.periods], outside=flow.outside) for name, flow in found.flow.items()],
        meetings=[MeetingResponse.model_validate(one) for one in found.meetings],
        work=WorkResponse.model_validate(found.work),
        resources=[ResourceTimesResponse.model_validate(one) for one in found.resources],
        other_resources=found.other_resources,
        nobody=found.nobody,
        hours=saved.hours,
    )


def _times(one: TypeTimes) -> ObjectTimesResponse:
    endings = [RuleEndingResponse(activity=activity, cases=cases) for activity, cases in one.other_endings]
    return ObjectTimesResponse.model_validate({**asdict(one), "other_endings": endings})


def delays(event_log_id: str, **choices: Any) -> EventLogDelaysResponse:
    """Il tempo fra oggetti collegati (``performance.delays``). Raises: come ``performance``."""
    _log, file, mapping = mapped_log(event_log_id)
    return EventLogDelaysResponse.model_validate(workbench.run(file, mapping, questions.delays, **choices))
