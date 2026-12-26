"""Le regole che le persone hanno detto, pronte da controllare su un event log.

Una quantita' del modello a oggetti («ogni fattura ha un solo ordine») e' gia' una regola, se il log ha i due oggetti.
Una regola detta a parole resta una frase: la si interpreta e la si conferma come quelle scritte dal consulente.
"""

from __future__ import annotations

from backend import workspace_database as wd
from backend.concepts import comparison, model
from backend.concepts.facts import Quantity
from backend.concepts.service import KnowledgeOff, ProjectNotFound, project_scope, seen_in
from backend.eventlog.rules import Linked, Rule
from backend.eventlog.service import mapped_log
from backend.memory.knowledge_graph import concepts as store
from backend.schemas.compliance import MAX_RULE_TEXT, DeclaredRuleResponse, RuleSource

#: Il minimo e il massimo di oggetti collegati. «Anche piu' di uno» non vieta niente.
_LIMITS: dict[Quantity, tuple[int | None, int | None]] = {"one": (1, 1), "at_most_one": (None, 1), "at_least_one": (1, None)}
_MAX_SOURCES = 20


def declared_rules(event_log_id: str) -> list[DeclaredRuleResponse]:
    """
    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ValueError: il log non e' mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    process = wd.get_process(log.process_id)
    if process is None:
        return []
    try:
        known = store.load(project_scope(process["project_id"]))
    except (KnowledgeOff, ProjectNotFound):
        return []
    built = model.build(known.statements, known.decisions)
    found = []
    sides = {(side.object, side.other): side for link in built.links for side in link.sides}
    for check in comparison.compare(built, seen_in(file, mapping)).sides:
        side = sides.get((check.object, check.other))
        if side is None or side.quantity not in _LIMITS:
            continue
        minimum, most = _LIMITS[side.quantity]
        found.append(DeclaredRuleResponse(
            rule=Rule(
                kind="linked_count", object_type=None if check.seen.object == mapping.case_type() else check.seen.object,
                linked=Linked(type=check.seen.other), minimum=minimum, times=most,
            ),
            sentence=None, sources=_sources([one.statement for one in side.stated if one.quantity == side.quantity]),
        ))
    for item in (item for one in built.objects for item in one.items if item.kind == "rule"):
        found.append(DeclaredRuleResponse(rule=None, sentence=item.fact.sentence()[:MAX_RULE_TEXT], sources=_sources(item.statements)))
    return found


def _sources(statements: list[model.Statement]) -> list[RuleSource]:
    return [
        RuleSource(quote=(one.quote or one.text)[:2000], source=one.source[:500], said_by=one.said_by[:300]) for one in statements[:_MAX_SOURCES]
    ]
