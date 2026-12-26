"""Le regole di compliance di un processo: si salvano, e si controllano su un suo event log."""

from __future__ import annotations

import json
from collections.abc import Iterable

from sqlalchemy.exc import IntegrityError

from backend.eventlog import questions, workbench
from backend.eventlog.rules import ColumnChoice, ObjectRulesReport, Outcome
from backend.eventlog.service import EventLogNotFound, mapped_log
from backend.schemas.compliance import (
    CaseEventResponse,
    ComplianceResponse,
    ComplianceRulesResponse,
    ObjectWordsResponse,
    OpenedCaseResponse,
    RuleCaseResponse,
    RuleCasesResponse,
    RuleColumnResponse,
    RuleEndingResponse,
    RuleObjectResponse,
    RuleProblemResponse,
    RuleResultResponse,
    RuleWordsResponse,
    SaveComplianceRulesRequest,
)
from backend.workspace_database import now_iso, tenant_id, tenant_row
from backend.workspace_storage import WorkspaceComplianceRules, WorkspaceProcess, workspace_connection


class ProcessNotFound(LookupError):
    pass


class RuleNotFound(LookupError):
    pass


class RulesChanged(ValueError):
    """Qualcun altro ha salvato le regole nel frattempo."""

    def __init__(self) -> None:
        super().__init__("Le regole sono state cambiate da un'altra finestra o da un collega: ricaricale prima di salvare.")


def rules_of(process_id: str) -> ComplianceRulesResponse:
    with workspace_connection() as session:
        row = tenant_row(session, WorkspaceComplianceRules, process_id)
        if row is None:
            return ComplianceRulesResponse(revision=0, closed_by=[], rules=[])
        return ComplianceRulesResponse(revision=row.revision, **json.loads(row.rules_json))


def save_rules(process_id: str, request: SaveComplianceRulesRequest) -> ComplianceRulesResponse:
    """Sostituisce le regole del processo. Una regola uguale a una precedente non si ripete.

    Raises:
        ProcessNotFound: il processo non esiste nel tenant.
        RulesChanged: ``revision`` non e' piu' quella salvata.
    """
    rules = [item for at, item in enumerate(request.rules) if all(item.rule != before.rule for before in request.rules[:at])]
    try:
        with workspace_connection() as session:
            if tenant_row(session, WorkspaceProcess, process_id) is None:
                raise ProcessNotFound(process_id)
            # Bloccata fino al commit: due salvataggi insieme leggerebbero la stessa versione.
            row = session.get(WorkspaceComplianceRules, process_id, with_for_update=True)
            if request.revision != (row.revision if row else 0):
                raise RulesChanged
            if row is None:
                row = WorkspaceComplianceRules(process_id=process_id, tenant_id=tenant_id(), revision=0)
                session.add(row)
            before = json.loads(row.rules_json) if row.rules_json else {}
            closed_by = before.get("closed_by", []) if request.closed_by is None else request.closed_by
            endings = before.get("endings", {}) if request.endings is None else request.endings
            hours = before.get("hours") if request.hours is None else request.hours.model_dump() if request.hours.days else None
            performers = before.get("performers", {}) if request.performers is None else request.performers.model_dump()
            saved = {"closed_by": closed_by, "endings": endings, "hours": hours, "performers": performers, "rules": [rule.model_dump() for rule in rules]}
            row.rules_json = json.dumps(saved)
            row.revision = request.revision + 1
            row.updated_at = now_iso()
    except IntegrityError as exc:
        # Due primi salvataggi insieme: ha vinto l'altro.
        raise RulesChanged from exc
    return ComplianceRulesResponse(revision=request.revision + 1, **saved)


def check(event_log_id: str) -> ComplianceResponse:
    """Le regole del processo sui casi del log, con il mapping salvato.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ValueError: il log non e' mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    report = workbench.run(
        file, mapping, questions.check_rules, rules=[item.rule for item in saved.rules], closed_by=tuple(saved.closed_by),
        endings=saved.endings,
    )
    return ComplianceResponse(
        revision=saved.revision,
        cases=report.cases,
        concluded=report.concluded,
        closed_by=list(report.closed_by),
        other_endings=[RuleEndingResponse(activity=activity, cases=cases) for activity, cases in report.other_endings],
        steps=list(report.steps),
        objects=[
            RuleObjectResponse(
                name=one.name, objects=one.objects, concluded=one.concluded, closed_by=list(one.closed_by),
                other_endings=[RuleEndingResponse(activity=activity, cases=cases) for activity, cases in one.other_endings], steps=list(one.steps),
            )
            for one in (report.objects if isinstance(report, ObjectRulesReport) else ())
        ],
        endings=saved.endings,
        rules=[
            RuleResultResponse(
                **item.model_dump(),
                counts=result.counts,
                reasons=result.reasons,
                problem=RuleProblemResponse(code=result.problem.code, name=result.problem.name, object=result.problem.object) if result.problem else None,
            )
            for item, result in zip(saved.rules, report.results, strict=True)
        ],
    )


def words(event_log_id: str) -> RuleWordsResponse:
    """Raises: EventLogNotFound, ValueError come ``check``."""
    _log, file, mapping = mapped_log(event_log_id)
    steps, columns, objects = workbench.run(file, mapping, questions.rule_words)
    return RuleWordsResponse(
        steps=steps,
        columns=_columns(columns),
        people=mapping.resource is not None,
        objects=[
            ObjectWordsResponse(name=one.name, is_case=one.is_case, steps=list(one.steps), columns=_columns(one.columns)) for one in objects
        ],
    )


def _columns(columns: Iterable[ColumnChoice]) -> list[RuleColumnResponse]:
    return [
        RuleColumnResponse(name=column.name, number=column.number, minimum=column.minimum, maximum=column.maximum, values=list(column.values))
        for column in columns
    ]


def cases(event_log_id: str, rule_id: str, outcome: Outcome, *, offset: int, limit: int) -> RuleCasesResponse:
    """I casi con quell'esito, una pagina alla volta.

    Raises:
        EventLogNotFound, ValueError: come ``check``.
        RuleNotFound: la regola non e' piu' fra quelle del processo.
    """
    log, file, mapping = mapped_log(event_log_id)
    saved = rules_of(log.process_id)
    rule = next((item.rule for item in saved.rules if item.id == rule_id), None)
    if rule is None:
        raise RuleNotFound(rule_id)
    total, page = workbench.run(
        file, mapping, questions.rule_cases,
        rule=rule, closed_by=tuple(saved.closed_by), endings=saved.endings, outcome=outcome, offset=offset, limit=limit,
    )
    return RuleCasesResponse(
        total=total, cases=[RuleCaseResponse(case_id=c.case_id, reason=c.reason, rows=list(c.rows), linked=list(c.linked)) for c in page]
    )


def open_case(event_log_id: str, case_id: str, object_type: str | None = None) -> OpenedCaseResponse:
    """Tutti gli eventi di un caso, o di un oggetto di un altro tipo.

    Raises:
        EventLogNotFound: il log non esiste nel tenant, o non ha quel caso.
        ValueError: il log non e' mappato.
    """
    _log, file, mapping = mapped_log(event_log_id)
    opened = workbench.run(file, mapping, questions.open_case, case_id=case_id, object_type=object_type)
    if opened is None:
        raise EventLogNotFound(case_id)
    return OpenedCaseResponse(case_id=case_id, events=[
        CaseEventResponse(
            activity=event.activity, start=event.start, end=event.end, person=event.resource, row=event.source_row, details=details
        )
        for event, details in zip(opened.events, opened.details, strict=True)
    ])
