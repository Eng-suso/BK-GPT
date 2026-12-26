"""Oggetti insoliti e associazioni con un esito, con le scelte salvate sul processo."""

from __future__ import annotations

from collections import Counter
from typing import Any

from backend.eventlog import questions, workbench
from backend.eventlog.anomalies import ORDER, ReasonKind
from backend.eventlog.associations import Outcome, OutcomeKind
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.compliance import rules_of
from backend.eventlog.service import mapped_log
from backend.schemas.anomalies import AnomalyResponse, EventLogAnomaliesResponse, EventLogAssociationsResponse, ReasonCount

_DAY = 86_400.0


def anomalies(event_log_id: str, *, object_type: str | None, kind: ReasonKind | None, offset: int, limit: int) -> EventLogAnomaliesResponse:
    """Gli oggetti che non si comportano come gli altri (``anomalies.anomalies``), una pagina alla volta.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownObjectType: il log non ha oggetti di quel tipo.
        ValueError: il log non e' mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    report = workbench.run(file, mapping, questions.anomalies, object_type=object_type, closed_by=tuple(saved.closed_by), endings=saved.endings)
    counts = Counter(name for one in report.found for name in {reason.kind for reason in one.reasons})
    chosen = [one for one in report.found if kind is None or any(reason.kind == kind for reason in one.reasons)]
    return EventLogAnomaliesResponse(
        object_type=report.object_type, choices=list(report.choices), objects=report.objects, concluded=report.concluded,
        closed_by=list(report.closed_by), steps=list(report.steps), flagged=len(report.found), kinds=[ReasonCount(kind=name, objects=counts[name]) for name in ORDER if counts[name]],
        total=len(chosen), found=[AnomalyResponse.model_validate(one) for one in chosen[offset:offset + limit]],
    )


def associations(
    event_log_id: str, *, object_type: str | None, kind: OutcomeKind, days: float | None, activity: str | None, rule_id: str | None,
) -> EventLogAssociationsResponse:
    """Che cosa si accompagna a un esito (``associations.associations``). Raises: come ``anomalies``; ``UnknownChoice`` per una scelta che manca."""
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    rule = None
    if kind == "rule":
        rule = next((one.rule for one in saved.rules if one.id == rule_id), None)
        if rule is None:
            raise UnknownChoice("La regola scelta non c'è più.")
        object_type = rule.object_type
    outcome = Outcome(kind, seconds=days * _DAY if kind == "duration" and days else None, activity=activity if kind == "activity" else None, rule=rule)
    report: Any = workbench.run(
        file, mapping, questions.associations, object_type=object_type, closed_by=tuple(saved.closed_by), endings=saved.endings, outcome=outcome,
    )
    return EventLogAssociationsResponse.model_validate(report)
