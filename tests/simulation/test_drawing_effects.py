"""M7: l'esito di una regola oggi e nella proposta, e i processi che vengono dopo."""

from datetime import UTC, datetime, timedelta

import pytest

from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.rules import Rule, RuleCondition
from backend.schemas.eventlog import LinkSideResponse, ProcessLinkResponse
from backend.simulation.drawing_effects import Reached, Share, downstream, rule_effect

START = datetime(2026, 1, 5, 9, tzinfo=UTC)


def _log(*cases: str) -> EventLog:
    return EventLog(origin="simulated", events=tuple(
        CanonicalEvent(
            case_id=str(case), activity=step, start=START + timedelta(hours=at), end=START + timedelta(hours=at + 1), resource="Ufficio",
        )
        for case, steps in enumerate(cases) for at, step in enumerate(steps)
    ))


def _effect(rule: Rule, today: EventLog, proposed: EventLog, *, drawn: str = "abc", kept: str = "abc"):
    def names(known: str):
        return lambda step: step if step in known else None

    return rule_effect(rule, today, proposed, in_today=names(drawn), in_proposed=names(kept))


MANY = 50
TWO_CONDITIONS = Rule(
    kind="must_happen", step="b", when=RuleCondition(column="Importo", operator="more_than", number=5000),
    also=(RuleCondition(column="Sede", operator="is", value="Roma"),),
)


@pytest.mark.parametrize(("rule", "today", "proposed", "status"), [
    (TWO_CONDITIONS, ["abc"], ["ac"], "condition"),
    (Rule(kind="must_happen", step="b"), ["abc"], ["abc"], "kept"),
    (Rule(kind="must_happen", step="b"), ["abc"], ["ac"], "broken"),
    (Rule(kind="must_happen", step="b"), ["ac"], ["ac"], "as_today"),
    (Rule(kind="must_happen", step="b"), ["ac"], ["ac", "abc"], "as_today"),
    # Vale solo per certe pratiche: la simulazione non sa quali.
    (Rule(kind="must_happen", step="b", when=RuleCondition(column="Importo", operator="more_than", number=5000)),
     ["abc"], ["ac"], "condition"),
    # Rispettata su tutti i casi: lo e' anche su quelli della condizione.
    (Rule(kind="must_happen", step="b", when=RuleCondition(column="Importo", operator="more_than", number=5000)),
     ["abc"], ["abc"], "kept"),
    (Rule(kind="different_people", step="a", other="b"), ["ab"], ["ab"], "people"),
])
def test_the_status_of_a_rule(rule: Rule, today: list[str], proposed: list[str], status: str) -> None:
    assert _effect(rule, _log(*today * MANY), _log(*proposed * MANY)).status == status


def test_a_step_taken_out_of_the_drawing_is_an_effect_not_an_error() -> None:
    today, proposed = _log(*["abc"] * MANY), _log(*["ac"] * MANY)

    must = _effect(Rule(kind="must_happen", step="b"), today, proposed, kept="ac")
    before = _effect(Rule(kind="before", step="b", other="c"), today, proposed, kept="ac")
    # «b» non c'e' piu': nessun caso ha bisogno che «c» lo segua. Il controllo resta senza lavoro.
    after = _effect(Rule(kind="after", step="b", other="c"), today, proposed, kept="ac")

    assert (must.status, before.status, after.status) == ("broken", "broken", "idle")
    assert must.today == Share(0, MANY) and must.proposed == Share(MANY, MANY)


def test_a_step_the_drawing_of_today_does_not_have() -> None:
    effect = _effect(Rule(kind="must_happen", step="z"), _log("abc"), _log("abc"))
    assert effect.status == "not_drawn" and effect.today is None


def test_a_difference_as_small_as_chance_is_not_blamed_on_the_drawing() -> None:
    rule = Rule(kind="must_not_happen", step="b")
    today = _log(*["ab"] * 20, *["ac"] * 80)
    assert _effect(rule, today, _log(*["ab"] * 24, *["ac"] * 76)).status == "as_today"
    assert _effect(rule, today, _log(*["ab"] * 40, *["ac"] * 60)).status == "broken"
    # Oggi non succede mai: anche un solo caso nuovo si dice.
    assert _effect(rule, _log(*["ac"] * 100), _log("ab", *["ac"] * 99)).status == "broken"


def _link(source: str, target: str, order: str = "clear", through: str | None = None) -> ProcessLinkResponse:
    side = LinkSideResponse(cases=10, linked=10, missing=0, outside=0, uncoded=0)
    return ProcessLinkResponse(
        from_process_id=source, to_process_id=target, from_column="x", to_column="x", chosen=False, order=order,
        codes=10, sent=side, received=side, after=10, during=0, before=0, wait=None, through=through,
    )


def test_downstream_follows_only_direct_links_with_a_direction() -> None:
    chain = [
        _link("acquisti", "magazzino"), _link("magazzino", "pagamenti"), _link("acquisti", "pagamenti", through="magazzino"),
        _link("acquisti", "vendite", order="mixed"), _link("fornitori", "acquisti"),
        # Un giro torna al punto di partenza: non si segue all'infinito.
        _link("pagamenti", "acquisti"),
    ]
    assert [(item.link.to_process_id, item.steps) for item in downstream("acquisti", chain)] == [("magazzino", 1), ("pagamenti", 2)]
    assert downstream("vendite", chain) == []
    assert all(isinstance(item, Reached) for item in downstream("fornitori", chain))
