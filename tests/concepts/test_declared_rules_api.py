"""Regole fra oggetti dall'API: dalla frase di un'intervista alla violazione e alle sue prove, e piu' consulenti insieme (OC-M6)."""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.concepts.test_object_model_api import (  # noqa: F401 - fixture
    SENTENCES, W, Person, Project, anna, api, model_reads, ok, pytestmark, signing_key,
)

#: O1 ha due fatture, O2 una, O3 nessuna; il pagamento di O1 arriva prima di una delle due.
ROWS = [
    {"Ordine": order, "Attivita": step, "Fine": f"2026-03-{day:02d}T09:00", "Fattura": invoice}
    for order, step, day, invoice in (
        ("O1", "Ordina", 1, ""), ("O1", "Registra", 3, "F1"), ("O1", "Paga", 5, ""), ("O1", "Registra", 7, "F2"), ("O1", "Chiudi", 9, ""),
        ("O2", "Ordina", 1, ""), ("O2", "Registra", 3, "F3"), ("O2", "Paga", 5, ""), ("O2", "Chiudi", 9, ""),
        ("O3", "Ordina", 1, ""), ("O3", "Paga", 4, ""), ("O3", "Chiudi", 9, ""),
    )
]
COUNT = {"kind": "linked_count", "linked": {"type": "Fattura"}, "minimum": 1, "times": 1}
PAID = {"kind": "before", "step": "Registra", "other": "Paga", "linked": {"type": "Fattura", "every": True}}


def _save(project, process, *rules, revision=0, **more):
    body = {"revision": revision, "rules": [one if "rule" in one else {"id": f"r{n}", "rule": one} for n, one in enumerate(rules)], **more}
    return project.person.put(f"{W}/processes/{process}/compliance-rules", json=body)


def _log(project) -> tuple[str, str]:
    log = project.events(ROWS, [("Fattura", "Fattura")])
    return log, ok(project.person.get(f"{W}/event-logs/{log}"))["process_id"]


def _cases(project, log, rule, outcome="violated"):
    return ok(project.person.get(f"{W}/event-logs/{log}/compliance/cases", params={"rule_id": rule, "outcome": outcome}))


def test_from_the_sentence_to_the_violation_and_to_what_proves_it(anna, model_reads):  # noqa: F811
    anna.told(SENTENCES)
    ok(anna.person.post(f"{anna.url}/read"))
    log, process = _log(anna)
    declared = ok(anna.person.get(f"{W}/event-logs/{log}/compliance/declared"))
    # «Una fattura per ordine, una sola» e' gia' una regola; «può avere più consegne» non vieta niente.
    [counted] = [one for one in declared if one["rule"]]
    assert {key: counted["rule"][key] for key in ("kind", "minimum", "times")} == {"kind": "linked_count", "minimum": 1, "times": 1}
    assert counted["rule"]["linked"]["type"] == "Fattura"
    assert [(one["quote"], one["source"]) for one in counted["sources"]] == [(SENTENCES[1], "Intervista.docx")]
    [told] = [one for one in declared if one["sentence"]]
    assert told["sentence"] == SENTENCES[3]

    saved = ok(_save(anna, process, {"id": "r0", "rule": counted["rule"], "sources": counted["sources"]}, {"id": "r1", "rule": PAID}))
    assert saved["rules"][0]["sources"] == counted["sources"]
    report = ok(anna.person.get(f"{W}/event-logs/{log}/compliance"))
    assert [one["counts"] for one in report["rules"]] == [
        {"violated": 2, "unknown": 0, "respected": 1, "not_applicable": 0}, {"violated": 1, "unknown": 0, "respected": 1, "not_applicable": 1},
    ]
    assert report["rules"][0]["sources"][0]["quote"] == SENTENCES[1]
    # La violazione porta alla fattura, e la fattura ai suoi eventi e alla riga del file.
    [late] = _cases(anna, log, "r1")["cases"]
    assert (late["case_id"], late["linked"]) == ("O1", ["F2"])
    opened = ok(anna.person.get(f"{W}/event-logs/{log}/case", params={"case_id": "F2", "object_type": "Fattura"}))
    assert [event["activity"] for event in opened["events"]] == ["Registra"]
    assert opened["events"][0]["row"] in late["rows"]


def test_the_consultant_says_what_closes_each_object(anna):  # noqa: F811
    log, process = _log(anna)
    rule = {"kind": "must_happen", "step": "Registra", "object_type": "Fattura"}
    ok(_save(anna, process, rule, endings={"Fattura": ["Registra"]}))
    report = ok(anna.person.get(f"{W}/event-logs/{log}/compliance"))
    [invoice] = report["objects"]
    assert (invoice["name"], invoice["objects"], invoice["concluded"], invoice["closed_by"]) == ("Fattura", 3, 3, ["Registra"])
    # Chi salva una regola senza parlare dei finali non li tocca.
    assert ok(_save(anna, process, rule, PAID, revision=1))["endings"] == {"Fattura": ["Registra"]}


def test_the_words_of_every_object(anna):  # noqa: F811
    log, _ = _log(anna)
    words = ok(anna.person.get(f"{W}/event-logs/{log}/compliance/words"))
    assert [(one["name"], one["is_case"], sorted(one["steps"])) for one in words["objects"]] == [
        ("Ordine", True, ["Chiudi", "Ordina", "Paga", "Registra"]), ("Fattura", False, ["Registra"]),
    ]


def test_another_account_sees_neither_the_rules_nor_the_objects(anna, api, signing_key, model_reads):  # noqa: F811
    anna.told(SENTENCES)
    ok(anna.person.post(f"{anna.url}/read"))
    log, process = _log(anna)
    ok(_save(anna, process, PAID))
    bruno = Project(Person(api, signing_key[0]))
    for path in ("compliance/declared", "compliance", "compliance/words", "compliance/cases?rule_id=r0", "case?case_id=F2&object_type=Fattura"):
        assert bruno.person.get(f"{W}/event-logs/{log}/{path}").status_code == 404, path
    assert _save(bruno, process, PAID, revision=1).status_code == 404


@pytest.mark.parametrize("rule", [
    {**COUNT, "minimum": 0}, {**COUNT, "minimum": 9, "times": 2}, {**COUNT, "linked": {"type": ""}}, {**COUNT, "linked": {"type": "x" * 201}},
    {**COUNT, "sql": "drop table"}, {**COUNT, "linked": None}, {**PAID, "each": True}, {**COUNT, "minimum": 10**30},
    {"kind": "linked_amount", "linked": {"type": "Fattura"}, "amount": {"column": "a", "linked_column": "b", "total": "equal", "tolerance_percent": -1}},
])
def test_a_hostile_or_senseless_rule_is_refused(anna, rule):  # noqa: F811
    _, process = _log(anna)
    assert _save(anna, process, rule).status_code == 422


def test_names_from_outside_are_only_names(anna):  # noqa: F811
    log, process = _log(anna)
    odd = "'; DROP TABLE x; -- <script>alert(1)</script> \u202e"
    ok(_save(anna, process, {**COUNT, "linked": {"type": odd}}, {**PAID, "step": odd}))
    first, second = ok(anna.person.get(f"{W}/event-logs/{log}/compliance"))["rules"]
    assert (first["problem"]["code"], first["problem"]["name"]) == ("unknown_object", odd)
    assert second["problem"] == {"code": "step_not_on_object", "name": odd, "object": "Fattura"}
    assert _cases(anna, log, "r0") == {"total": 0, "cases": []}
    assert anna.person.get(f"{W}/event-logs/{log}/case", params={"case_id": "F2", "object_type": odd}).status_code == 404


def test_colleagues_on_the_same_rules_lose_nothing(anna):  # noqa: F811
    """Sei persone aggiungono una regola insieme: chi arriva tardi rilegge e riprova, e alla fine ci sono tutte."""
    log, process = _log(anna)

    def add(number: int) -> int:
        tries = 0
        while True:
            now = ok(anna.person.get(f"{W}/event-logs/{log}/compliance"))
            mine = {"id": f"m{number}", "rule": {**COUNT, "times": number + 1}}
            kept = [{key: one[key] for key in ("id", "text", "rule", "sources")} for one in now["rules"]]
            answer = _save(anna, process, *kept, mine, revision=now["revision"])
            if answer.status_code == 200:
                return tries
            assert answer.status_code == 409
            tries += 1

    with ThreadPoolExecutor(6) as together:
        tries = list(together.map(add, range(6)))
    report = ok(anna.person.get(f"{W}/event-logs/{log}/compliance"))
    assert sorted(one["id"] for one in report["rules"]) == [f"m{n}" for n in range(6)]
    assert report["revision"] == 6 and sum(tries) > 0


def test_many_consultants_at_once_each_get_their_own_answers(api, signing_key):  # noqa: F811
    people = [Project(Person(api, signing_key[0])) for _ in range(4)]
    logs = [_log(one) for one in people]
    for number, (one, (_, process)) in enumerate(zip(people, logs, strict=True)):
        ok(_save(one, process, {**COUNT, "minimum": None, "times": number + 1}, PAID))
    # Chi chiede un massimo di una fattura ha una violazione, gli altri nessuna.
    work = [(number, kind) for number in range(4) for kind in ("check", "cases", "words") for _ in range(4)]
    random.Random(6).shuffle(work)

    def ask(job):
        number, kind = job
        one, (log, _) = people[number], logs[number]
        if kind == "check":
            return ok(one.person.get(f"{W}/event-logs/{log}/compliance"))["rules"][0]["counts"]["violated"] == int(number == 0)
        if kind == "cases":
            return [case["case_id"] for case in _cases(one, log, "r1")["cases"]] == ["O1"]
        return len(ok(one.person.get(f"{W}/event-logs/{log}/compliance/words"))["objects"]) == 2

    with ThreadPoolExecutor(12) as together:
        assert all(together.map(ask, work))
