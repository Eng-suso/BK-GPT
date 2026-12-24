"""Le regole di compliance: quattro esiti, e ogni «non si puo' sapere» con il suo motivo."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.eventlog import rules as rules_module
from backend.eventlog.mapping import ColumnMapping, NumberFormat, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table
from backend.eventlog.rules import Rule, RuleCondition, check_rules, condition_columns, rule_cases

MAPPING = ColumnMapping(
    case_id=("caso",), activity=("passo",), end="fine", resource="persona",
    timestamps=TimestampFormat(timezone="UTC"), numbers=NumberFormat(decimal=",", thousands="."),
)
START = datetime(2026, 1, 1)
Step = tuple[str, float] | tuple[str, float, str]


def _log(cases: dict[str, list[Step]], amounts: dict[str, str] | None = None):
    """I casi della prova in mezzo a 40 casi regolari, che danno al log un periodo e un finale."""
    regular = {f"r{i}": [("Ordine", 2 * i), ("Merce", 2 * i + 3), ("Paga", 2 * i + 10)] for i in range(40)}
    rows = tuple(
        (case, step[0], (START + timedelta(days=step[1])).isoformat(), step[2] if len(step) > 2 else "anna",
         (amounts or {}).get(case, "100,00"))
        for case, steps in ({**regular, **cases}).items() for step in steps
    )
    table = Table(header=("caso", "passo", "fine", "persona", "importo"), rows=rows)
    log, _ = apply_mapping(table, MAPPING)
    return log, table


def _verdicts(rule: Rule, cases: dict[str, list[Step]], amounts: dict[str, str] | None = None) -> dict[str, tuple[str, str | None]]:
    log, table = _log(cases, amounts)
    found = {}
    for outcome in ("respected", "violated", "unknown", "not_applicable"):
        _, page = rule_cases(log, table, MAPPING, rule, closed_by=("Paga",), outcome=outcome, offset=0, limit=1000)
        found.update({verdict.case_id: (verdict.outcome, verdict.reason) for verdict in page})
    assert len(found) == 40 + len(cases)
    return {case: found[case] for case in cases}


def test_a_step_must_come_before_another() -> None:
    rule = Rule(kind="before", step="Merce", other="Paga")
    assert _verdicts(rule, {
        "giusto": [("Ordine", 30), ("Merce", 31), ("Paga", 40)],
        "invertito": [("Ordine", 30), ("Paga", 35), ("Merce", 36)],
        "senza": [("Ordine", 30), ("Paga", 35)],
        "stessa_ora": [("Ordine", 30), ("Merce", 35), ("Paga", 35)],
        "non_pagato": [("Ordine", 30), ("Merce", 35)],
        # Comincia al bordo dell'estrazione, senza l'ordine: la merce puo' essere arrivata prima.
        "gia_iniziato": [("Paga", 1)],
    }) == {
        "giusto": ("respected", None),
        "invertito": ("violated", "wrong_order"),
        "senza": ("violated", "missing"),
        "stessa_ora": ("unknown", "same_time"),
        "non_pagato": ("not_applicable", None),
        "gia_iniziato": ("unknown", "cut_at_start"),
    }


def test_each_occurrence_can_need_a_step_of_its_own() -> None:
    cases: dict[str, list[Step]] = {
        "due_e_due": [("Merce", 31), ("Merce", 32), ("Paga", 40), ("Paga", 41)],
        "una_sola": [("Merce", 31), ("Paga", 40), ("Paga", 41)],
        "tardi": [("Merce", 31), ("Paga", 40), ("Paga", 41), ("Merce", 42)],
        "senza": [("Ordine", 30), ("Paga", 40)],
        "stessa_ora": [("Merce", 31), ("Paga", 40), ("Merce", 41), ("Paga", 41)],
        # La seconda merce, alla stessa ora, non puo' coprire tutti e due i pagamenti che restano.
        "comunque_no": [("Merce", 41), ("Paga", 41), ("Paga", 41, "bea")],
        "non_pagato": [("Ordine", 30), ("Merce", 31)],
        "gia_iniziato": [("Merce", 0.5), ("Paga", 1), ("Paga", 1.5)],
    }
    assert _verdicts(Rule(kind="before", step="Merce", other="Paga", each=True), cases) == {
        "due_e_due": ("respected", None),
        "una_sola": ("violated", "too_few"),
        "tardi": ("violated", "wrong_order"),
        "senza": ("violated", "missing"),
        "stessa_ora": ("unknown", "same_time"),
        "comunque_no": ("violated", "too_few"),
        "non_pagato": ("not_applicable", None),
        "gia_iniziato": ("unknown", "cut_at_start"),
    }
    # Senza il conteggio basta la prima merce.
    assert _verdicts(Rule(kind="before", step="Merce", other="Paga"), cases)["una_sola"] == ("respected", None)


def test_a_missing_step_is_a_violation_only_when_the_case_is_over() -> None:
    rule = Rule(kind="must_happen", step="Merce")
    assert _verdicts(rule, {
        "c'e'": [("Ordine", 30), ("Merce", 31)],
        "chiuso": [("Ordine", 30), ("Paga", 35)],
        "aperto": [("Ordine", 30)],
    }) == {"c'e'": ("respected", None), "chiuso": ("violated", "missing"), "aperto": ("unknown", "still_open")}


def test_a_step_that_must_not_happen_can_still_happen_in_an_open_case() -> None:
    rule = Rule(kind="must_not_happen", step="Sblocca")
    assert _verdicts(rule, {
        "sbloccato": [("Ordine", 30), ("Sblocca", 31)],
        "pulito": [("Ordine", 30), ("Paga", 35)],
        "aperto": [("Ordine", 30)],
    }) == {"sbloccato": ("violated", "happened"), "pulito": ("respected", None), "aperto": ("unknown", "still_open")}


def test_a_step_must_follow_within_some_days() -> None:
    rule = Rule(kind="after", step="Merce", other="Paga", within_days=10)
    assert _verdicts(rule, {
        "in_tempo": [("Merce", 30), ("Paga", 40)],
        "tardi": [("Merce", 30), ("Paga", 40.5)],
        # Ancora aperti alla fine del log (giorno 88): per uno il termine e' passato, per l'altro no.
        "scaduto": [("Ordine", 60), ("Merce", 61)],
        "in_corso": [("Ordine", 80), ("Merce", 83)],
        "seconda_senza": [("Merce", 30), ("Paga", 35), ("Merce", 36)],
        "niente_merce": [("Ordine", 30), ("Paga", 40)],
    }) == {
        "in_tempo": ("respected", None),
        "tardi": ("violated", "late"),
        "scaduto": ("violated", "late"),
        "in_corso": ("unknown", "still_open"),
        "seconda_senza": ("violated", "missing"),
        "niente_merce": ("not_applicable", None),
    }


def test_a_step_happens_at_most_some_times() -> None:
    rule = Rule(kind="at_most", step="Merce", times=1)
    assert _verdicts(rule, {
        "due": [("Merce", 30), ("Merce", 31)],
        "una": [("Merce", 30), ("Paga", 31)],
        "una_per_ora": [("Merce", 30)],
    }) == {"due": ("violated", "too_many"), "una": ("respected", None), "una_per_ora": ("unknown", "still_open")}


def test_two_steps_done_by_different_people() -> None:
    rule = Rule(kind="different_people", step="Ordine", other="Paga")
    assert _verdicts(rule, {
        "diverse": [("Ordine", 30, "anna"), ("Paga", 35, "bruno")],
        "stessa": [("Ordine", 30, "anna"), ("Paga", 35, "anna")],
        # Molti gestionali scrivono NONE quando non c'e' nessuno: non e' la stessa persona.
        "nessuno": [("Ordine", 30, "NONE"), ("Paga", 35, "NONE")],
        "un_passo": [("Ordine", 30, "anna")],
    }) == {
        "diverse": ("respected", None),
        "stessa": ("violated", "same_person"),
        "nessuno": ("unknown", "no_person"),
        "un_passo": ("not_applicable", None),
    }


def test_a_condition_limits_the_rule_to_some_cases() -> None:
    rule = Rule(
        kind="before", step="Merce", other="Paga",
        when=RuleCondition(column="importo", operator="at_least", number=10_000),
    )
    bad: list[Step] = [("Ordine", 30), ("Paga", 35)]
    assert _verdicts(rule, dict.fromkeys(("grande", "pari", "piccolo", "vuoto", "illeggibile"), bad), {
        "grande": "12.500,00", "pari": "10.000,00", "piccolo": "9.999,99", "vuoto": "", "illeggibile": "molto",
    }) == {
        "grande": ("violated", "missing"),
        "pari": ("violated", "missing"),
        "piccolo": ("not_applicable", None),
        "vuoto": ("unknown", "no_value"),
        "illeggibile": ("unknown", "not_a_number"),
    }


def test_all_the_conditions_must_hold() -> None:
    rule = Rule(
        kind="must_happen", step="Merce",
        when=RuleCondition(column="importo", operator="at_least", number=1000),
        also=(RuleCondition(column="persona", operator="is", value="Bea"),),
    )
    def bad(person: str) -> list[Step]:
        return [("Ordine", 30, person), ("Paga", 35, person)]

    assert _verdicts(rule, {"tutte": bad("bea"), "una": bad("carlo"), "vuoto": bad("bea"), "vuoto_ma_no": bad("carlo")}, {
        "tutte": "2.000,00", "una": "2.000,00", "vuoto": "", "vuoto_ma_no": "",
    }) == {
        "tutte": ("violated", "missing"),
        "una": ("not_applicable", None),
        "vuoto": ("unknown", "no_value"),
        # Il valore che manca non conta: l'altra condizione esclude gia' il caso.
        "vuoto_ma_no": ("not_applicable", None),
    }


def test_a_condition_on_a_value_ignores_the_case_of_letters() -> None:
    cases: dict[str, list[Step]] = {"si": [("Ordine", 30), ("Paga", 35)], "no": [("Ordine", 30), ("Paga", 35)]}
    for operator, expected in (("is", ("violated", "not_applicable")), ("is_not", ("not_applicable", "violated"))):
        when = RuleCondition(column="importo", operator=operator, value="alto")
        found = _verdicts(Rule(kind="must_happen", step="Merce", when=when), cases, {"si": "ALTO", "no": "basso"})
        assert (found["si"][0], found["no"][0]) == expected


def test_the_report_counts_every_case_once_and_says_why() -> None:
    log, table = _log({"senza": [("Ordine", 30), ("Paga", 35)], "aperto": [("Ordine", 84)]})
    report = check_rules(log, table, MAPPING, [Rule(kind="must_happen", step="Merce")], closed_by=("Paga",))

    [result] = report.results
    assert result.counts == {"violated": 1, "unknown": 1, "respected": 40, "not_applicable": 0}
    assert result.reasons == {"missing": 1, "still_open": 1}
    assert (report.cases, report.concluded, report.closed_by, report.other_endings) == (42, 41, ("Paga",), (("Ordine", 1),))


def test_a_rule_the_log_cannot_check_says_what_is_missing() -> None:
    log, table = _log({})
    without_people = MAPPING.model_copy(update={"resource": None})
    rules = [
        Rule(kind="must_happen", step="Collaudo"),
        Rule(kind="must_happen", step="Merce", when=RuleCondition(column="sede", operator="is", value="Roma")),
        Rule(kind="different_people", step="Ordine", other="Paga"),
    ]
    report = check_rules(log, table, without_people, rules, closed_by=("Passo di un altro log",))

    assert [(result.problem.code, result.problem.name) for result in report.results if result.problem] == [
        ("unknown_step", "Collaudo"), ("unknown_column", "sede"), ("no_people_column", None),
    ]
    assert report.closed_by == ("Paga",)


def test_condition_columns_say_what_they_contain() -> None:
    log, table = _log({}, {"r0": "1.500,50"})
    assert [(c.name, c.number, c.minimum, c.maximum) for c in condition_columns(log, table, MAPPING)] == [
        ("persona", False, None, None), ("importo", True, 100.0, 1500.5),
    ]


@pytest.mark.parametrize("bad", [
    {"kind": "before", "step": "Merce"},
    {"kind": "must_happen", "step": "Merce", "other": "Paga"},
    {"kind": "before", "step": "Merce", "other": "Merce"},
    {"kind": "before", "step": "Merce", "other": "Paga", "within_days": 3},
    {"kind": "after", "step": "Merce", "other": "Paga", "each": True},
    {"kind": "must_happen", "step": "Merce", "also": [{"column": "importo", "operator": "is", "value": "10"}]},
    {"kind": "at_most", "step": "Merce"},
    {"kind": "must_happen", "step": "Merce", "when": {"column": "importo", "operator": "is"}},
    {"kind": "must_happen", "step": "Merce", "when": {"column": "importo", "operator": "at_least", "value": "10"}},
])
def test_a_half_written_rule_is_refused(bad: dict) -> None:
    with pytest.raises(ValidationError):
        Rule.model_validate(bad)


def test_a_new_rule_does_not_check_the_known_ones_again(monkeypatch: pytest.MonkeyPatch) -> None:
    log, table = _log({"senza": [("Ordine", 30), ("Paga", 35)]})
    checked: list[str] = []
    original = rules_module._Checker.verdicts
    monkeypatch.setattr(rules_module._Checker, "verdicts", lambda self, rule: checked.append(rule.kind) or original(self, rule))
    first, second = Rule(kind="before", step="Merce", other="Paga"), Rule(kind="must_happen", step="Merce")
    known: dict = {}
    alone = check_rules(log, table, MAPPING, [first], known=known)
    both = check_rules(log, table, MAPPING, [first, second], known=known)
    assert checked == ["before", "must_happen"]
    assert both.results[0] == alone.results[0] and both.results[0].counts["violated"] == 1
    # Altri finali possono cambiare gli esiti: si ricontrolla.
    check_rules(log, table, MAPPING, [first], closed_by=("Merce",), known=known)
    assert checked == ["before", "must_happen", "before"]


@pytest.mark.parametrize(("steps", "outcome", "reason"), [
    ([("Ordine", 1), ("Merce", 2), ("Paga", 9)], "respected", None),
    ([("Ordine", 1), ("Fattura", 2), ("Merce", 3), ("Paga", 9)], "violated", "not_next"),
    # Alla stessa ora: Merce potrebbe essere la prima o la seconda.
    ([("Ordine", 1), ("Fattura", 2), ("Merce", 2), ("Paga", 9)], "unknown", "same_time"),
    ([("Ordine", 1), ("Merce", 1), ("Paga", 9)], "unknown", "same_time"),
    # Qualunque sia l'ordine, Merce non segue subito.
    ([("Ordine", 1), ("Fattura", 1), ("Paga", 9)], "violated", "not_next"),
    ([("Paga", 1), ("Ordine", 5)], "violated", "missing"),
    ([("Ordine", 5)], "unknown", "still_open"),
    ([("Paga", 1)], "not_applicable", None),
])
def test_the_next_event(steps: list, outcome: str, reason: str | None) -> None:
    log, table = _log({"caso": steps, "altro": [("Ordine", 1), ("Merce", 2), ("Fattura", 3), ("Paga", 30)]})
    checker = rules_module._Checker(log, table, MAPPING, ("Paga",))
    verdict = dict(checker.verdicts(Rule(kind="right_after", step="Ordine", other="Merce")))["caso"]
    assert (verdict.outcome, verdict.reason) == (outcome, reason)


def test_activities_that_exclude_each_other() -> None:
    log, table = _log({
        "due": [("Ordine", 29), ("Merce", 30), ("Fattura", 32)], "uno": [("Ordine", 29), ("Merce", 30), ("Paga", 35)],
        "aperto": [("Ordine", 29), ("Merce", 30)], "nessuno": [("Ordine", 30)],
    })
    checker = rules_module._Checker(log, table, MAPPING, ("Paga",))
    found = dict(checker.verdicts(Rule(kind="not_together", step="Merce", other="Fattura")))
    assert {case: verdict.outcome for case, verdict in found.items() if not case.startswith("r")} == {
        "due": "violated", "uno": "respected", "aperto": "unknown", "nessuno": "not_applicable",
    }
