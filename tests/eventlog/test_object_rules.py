"""Le regole che parlano di piu' oggetti: esempi contati a mano, poi log a caso contro una seconda versione in SQL."""

import json
import random
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.eventlog import questions
from backend.eventlog.linked import ACTIVITY, TIMESTAMP
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import read_table
from backend.eventlog.rules import Rule
from backend.eventlog.workbench import Prepared
from scripts.object_rules_reference import Log, database, violations

START = datetime(2026, 1, 1)
ENDINGS = {"articolo": ["Chiudi"]}


def _prepared(events, links=(), prices=(), case="ordine"):
    """``events``: (attività, giorno, persona, [codici]); un codice che comincia per «o» e' un ordine, per «a» un articolo."""
    kind = {"o": "ordine", "a": "articolo"}
    codes = sorted({code for *_, touched in events for code in touched} | {code for link in links for code in link} | {code for code, _ in prices})
    linked: dict[str, list[str]] = {}
    for one, other in links:
        linked.setdefault(one, []).append(other)
    file = {
        "objectTypes": [{"name": name, "attributes": [{"name": "prezzo", "type": "float"}]} for name in kind.values()],
        "eventTypes": [{"name": name, "attributes": [{"name": "persona", "type": "string"}]} for name in sorted({event[0] for event in events})],
        "objects": [
            {
                "id": code, "type": kind[code[0]],
                "attributes": [{"name": "prezzo", "time": "1970-01-01T00:00:00Z", "value": price} for owner, price in prices if owner == code],
                "relationships": [{"objectId": other, "qualifier": ""} for other in linked.get(code, ())],
            }
            for code in codes
        ],
        "events": [
            {
                "id": f"e{at}", "type": name, "time": (START + timedelta(days=day)).isoformat() + "Z",
                "attributes": [{"name": "persona", "value": person}] if person else [],
                "relationships": [{"objectId": code, "qualifier": ""} for code in touched],
            }
            for at, (name, day, person, touched) in enumerate(events)
        ],
    }
    table = read_table("log.json", json.dumps(file).encode())
    mapping = ColumnMapping(case_id=(case,), activity=(ACTIVITY,), timestamp=TIMESTAMP, resource="persona")
    return Prepared(table, mapping, *apply_mapping(table, mapping))


def _check(prepared, rule, closed_by=("Chiudi",)):
    result = questions.check_rules(prepared, rules=[rule], closed_by=closed_by, endings=ENDINGS).results[0]
    assert result.problem is None, result.problem
    found = {}
    for outcome in ("violated", "unknown", "respected", "not_applicable"):
        total, cases = questions.rule_cases(prepared, rule=rule, closed_by=closed_by, endings=ENDINGS, outcome=outcome, offset=0, limit=10**6)
        assert total == len(cases) == result.counts[outcome]
        found |= {case.case_id: case for case in cases}
    return found


def _outcomes(prepared, rule):
    return {code: (case.outcome, case.reason) for code, case in _check(prepared, rule).items()}


ARTICLES = {"type": "articolo"}
#: o1 ha a1 e a2, o2 ha a3. I legami sono scritti nel file.
LINKS = [("o1", "a1"), ("o1", "a2"), ("o2", "a3")]
EVENTS = [
    ("Ordina", 0, "Anna", ["o1", "a1", "a2"]), ("Ordina", 0, "Anna", ["o2", "a3"]),
    ("Preleva", 1, "Bruno", ["a1"]), ("Preleva", 5, "Anna", ["a2"]), ("Preleva", 1, "Bruno", ["a3"]),
    ("Spedisci", 3, "Carla", ["o1", "a1"]), ("Spedisci", 3, "Carla", ["o2", "a3"]),
    ("Chiudi", 9, "Anna", ["o1"]), ("Chiudi", 9, "Anna", ["o2"]), ("Chiudi", 9, "Anna", ["a1", "a2", "a3"]),
]


@pytest.mark.parametrize(("rule", "expected"), [
    ({"kind": "before", "step": "Preleva", "other": "Spedisci"}, {"o1": ("violated", "wrong_order"), "o2": ("respected", None)}),
    ({"kind": "before", "step": "Preleva", "other": "Spedisci", "linked": {"type": "articolo", "every": False}},
     {"o1": ("respected", None), "o2": ("respected", None)}),
    ({"kind": "after", "step": "Ordina", "other": "Preleva", "within_days": 2}, {"o1": ("violated", "late"), "o2": ("respected", None)}),
    ({"kind": "after", "step": "Ordina", "other": "Preleva", "within_days": 2, "linked": {"type": "articolo", "every": False}},
     {"o1": ("respected", None), "o2": ("respected", None)}),
    ({"kind": "different_people", "step": "Ordina", "other": "Preleva"}, {"o1": ("violated", "same_person"), "o2": ("respected", None)}),
    ({"kind": "not_together", "step": "Chiudi", "other": "Preleva"}, {"o1": ("violated", "both"), "o2": ("violated", "both")}),
    ({"kind": "with_all", "step": "Spedisci"}, {"o1": ("violated", "not_with_all"), "o2": ("respected", None)}),
    ({"kind": "linked_count", "times": 1}, {"o1": ("violated", "too_many_linked"), "o2": ("respected", None)}),
    ({"kind": "linked_count", "minimum": 2}, {"o1": ("respected", None), "o2": ("violated", "too_few_linked")}),
    ({"kind": "linked_count", "step": "Spedisci", "minimum": 2}, {"o1": ("violated", "too_few_linked"), "o2": ("violated", "too_few_linked")}),
    # Prelevato e non ancora spedito: lo stato e' dell'articolo, il passo vietato dell'ordine.
    ({"kind": "not_while", "step": "Chiudi", "other": "Preleva", "until": "Spedisci"}, {"o1": ("violated", "in_state"), "o2": ("respected", None)}),
])
def test_every_form_between_an_order_and_its_articles(rule, expected):
    assert _outcomes(_prepared(EVENTS, LINKS), Rule(**{"linked": ARTICLES, **rule})) == expected


def test_a_violation_names_the_events_and_the_objects_that_prove_it():
    case = _check(_prepared(EVENTS, LINKS), Rule(kind="before", step="Preleva", other="Spedisci", linked=ARTICLES))["o1"]
    assert case.linked == ("a2",)
    assert case.rows == (7, 5)  # la spedizione e il prelievo di a2, che viene dopo


def test_the_usual_forms_apply_to_every_object_type():
    found = _outcomes(_prepared(EVENTS, LINKS), Rule(kind="before", object_type="articolo", step="Preleva", other="Spedisci"))
    assert found == {"a1": ("respected", None), "a2": ("not_applicable", None), "a3": ("respected", None)}


def test_a_state_of_the_same_object():
    rule = Rule(kind="not_while", object_type="articolo", step="Chiudi", other="Preleva", until="Spedisci")
    found = _outcomes(_prepared(EVENTS, LINKS), rule)
    assert found == {"a1": ("respected", None), "a2": ("violated", "in_state"), "a3": ("respected", None)}


def test_the_same_work_on_both_objects_is_not_the_same_person_twice():
    """«Chiudi» di o1 e «Chiudi» di a1 sono due eventi; un evento solo che tocca tutti e due no."""
    rule = Rule(kind="different_people", step="Ordina", other="Ordina", linked=ARTICLES)
    assert {one for one, _ in _outcomes(_prepared(EVENTS, LINKS), rule).values()} == {"not_applicable"}
    assert _outcomes(_prepared(EVENTS, LINKS), Rule(kind="different_people", step="Chiudi", other="Chiudi", linked=ARTICLES))["o1"][0] == "violated"


@pytest.mark.parametrize(("total", "tolerance", "expected"), [
    ("equal", 0, {"o1": "violated", "o2": "respected"}), ("equal", 10, {"o1": "respected", "o2": "respected"}),
    ("at_most", 0, {"o1": "violated", "o2": "respected"}), ("at_least", 0, {"o1": "respected", "o2": "respected"}),
])
def test_an_amount_and_the_sum_of_the_linked_ones(total, tolerance, expected):
    prices = [("o1", 100), ("a1", 60), ("a2", 45), ("o2", 0.3), ("a3", 0.3)]
    amount = {"column": "ordine · prezzo", "linked_column": "articolo · prezzo", "total": total, "tolerance_percent": tolerance}
    found = _outcomes(_prepared(EVENTS, LINKS, prices), Rule(kind="linked_amount", linked=ARTICLES, amount=amount))
    assert {code: outcome for code, (outcome, _) in found.items()} == expected


def test_an_amount_that_is_not_written_is_not_guessed():
    amount = {"column": "ordine · prezzo", "linked_column": "articolo · prezzo", "total": "equal"}
    prices = [("o1", 100), ("a1", 100), ("a3", 5)]
    found = _check(_prepared(EVENTS, LINKS, prices), Rule(kind="linked_amount", linked=ARTICLES, amount=amount))
    assert [(found[one].outcome, found[one].reason, found[one].linked) for one in ("o1", "o2")] == [
        ("unknown", "no_value", ("a2",)), ("unknown", "no_value", ()),
    ]


def test_a_link_the_data_do_not_explain_gives_no_answer():
    """Una spedizione con due ordini e due articoli non dice quale articolo e' di quale ordine."""
    events = [
        ("Crea", 0, "", ["o1"]), ("Crea", 0, "", ["o2"]), ("Crea", 0, "", ["o3", "a3"]), ("Preleva", 1, "", ["a1", "a2", "a3"]),
        ("Spedisci", 2, "", ["o1", "o2", "a1", "a2"]), ("Spedisci", 2, "", ["o3", "a3"]),
        ("Chiudi", 3, "", ["o1"]), ("Chiudi", 3, "", ["o2"]), ("Chiudi", 3, "", ["o3"]),
    ]
    found = _outcomes(_prepared(events), Rule(kind="linked_count", linked=ARTICLES, minimum=1, times=1))
    assert found == {"o1": ("unknown", "unclear_link"), "o2": ("unknown", "unclear_link"), "o3": ("respected", None)}


def test_an_order_with_a_known_article_is_not_sure_when_another_article_has_no_owner():
    events = [
        ("Crea", 0, "", ["o1", "a1"]), ("Crea", 0, "", ["o2", "a2"]), ("Spedisci", 2, "", ["o1", "o2", "a1", "a2", "a4"]),
        ("Chiudi", 3, "", ["o1"]), ("Chiudi", 3, "", ["o2"]),
    ]
    rule = Rule(kind="linked_count", linked=ARTICLES, times=1)
    assert _outcomes(_prepared(events), rule) == {"o1": ("unknown", "unclear_link"), "o2": ("unknown", "unclear_link")}
    # Senza l'articolo di nessuno, gli altri si spiegano tutti.
    events[2] = ("Spedisci", 2, "", ["o1", "o2", "a1", "a2"])
    assert _outcomes(_prepared(events), rule) == {"o1": ("respected", None), "o2": ("respected", None)}


def test_an_open_object_may_still_get_what_is_missing():
    events = [*EVENTS, ("Ordina", 8, "Anna", ["o9"])]
    found = _outcomes(_prepared(events, LINKS), Rule(kind="linked_count", linked=ARTICLES, minimum=1))
    assert found["o9"][0] == "unknown"


@pytest.mark.parametrize(("rule", "code", "name", "where"), [
    ({"object_type": "bolla", "kind": "must_happen", "step": "Ordina"}, "unknown_object", "bolla", None),
    ({"linked": {"type": "ordine"}, "kind": "linked_count", "times": 1}, "same_object", "ordine", None),
    ({"object_type": "articolo", "kind": "must_happen", "step": "Fattura"}, "step_not_on_object", "Fattura", "articolo"),
    ({"kind": "before", "step": "Annulla", "other": "Spedisci", "linked": ARTICLES}, "step_not_on_object", "Annulla", "articolo"),
    ({"kind": "linked_amount", "linked": ARTICLES, "amount": {"column": "x", "linked_column": "y", "total": "equal"}}, "unknown_column", "x", None),
])
def test_a_rule_the_data_cannot_answer_says_why(rule, code, name, where):
    prepared = _prepared([*EVENTS, ("Fattura", 7, "", ["o1"])], LINKS)
    problem = questions.check_rules(prepared, rules=[Rule(**rule)], endings={}).results[0].problem
    assert problem is not None
    assert (problem.code, problem.name, problem.object) == (code, name, where)


def test_types_that_are_never_linked_accuse_nobody():
    prepared = _prepared([("Crea", 0, "", ["o1"]), ("Preleva", 1, "", ["a1"])])
    problem = questions.check_rules(prepared, rules=[Rule(kind="linked_count", linked=ARTICLES, minimum=1)]).results[0].problem
    assert problem is not None and problem.code == "no_links"


@pytest.mark.parametrize("rule", [
    {"kind": "before", "other": "B"},  # senza attività
    {"kind": "linked_count", "times": 1},  # senza oggetto collegato
    {"kind": "linked_count", "linked": ARTICLES},  # senza limiti
    {"kind": "linked_count", "linked": ARTICLES, "minimum": 3, "times": 2},
    {"kind": "must_happen", "step": "A", "linked": ARTICLES},
    {"kind": "before", "step": "A", "other": "B", "linked": ARTICLES, "each": True},
    {"kind": "linked_amount", "linked": ARTICLES},
    {"kind": "before", "step": "A", "other": "B", "minimum": 1},
    {"kind": "before", "step": "A", "other": "B", "until": "C"},
    {"kind": "not_while", "step": "A", "other": "B", "until": "B"},
    {"kind": "before", "step": "A", "other": "A"},
])
def test_a_rule_that_makes_no_sense_is_refused(rule):
    with pytest.raises(ValidationError):
        Rule(**rule)


def test_rules_without_objects_get_the_same_answer_beside_the_others():
    prepared, plain = _prepared(EVENTS, LINKS), Rule(kind="before", step="Ordina", other="Spedisci")
    alone = questions.check_rules(prepared, rules=[plain])
    beside = questions.check_rules(_prepared(EVENTS, LINKS), rules=[Rule(kind="linked_count", linked=ARTICLES, times=1), plain])
    assert alone.results[0] == beside.results[1]
    assert [one.name for one in beside.objects] == ["articolo"]


# --------------------------------------------------------------------------- #
# La seconda versione
# --------------------------------------------------------------------------- #

STEPS = ("Ordina", "Preleva", "Blocca", "Sblocca", "Spedisci")


def _anything(seed):
    """Un log a caso: ordini con piu' articoli, articoli di piu' ordini, legami scritti o solo dimostrati dagli eventi."""
    pick = random.Random(seed)
    orders, articles = [f"o{n}" for n in range(pick.randint(2, 6))], [f"a{n}" for n in range(pick.randint(2, 8))]
    owned = [(pick.choice(orders), article) for article in articles] + [(pick.choice(orders), pick.choice(articles))] * pick.randint(0, 1)
    events = [("Ordina", pick.randint(0, 3), "Anna", [order]) for order in orders]
    for _ in range(pick.randint(8, 40)):
        order, article = pick.choice(owned)
        touched = pick.choice([[order], [article], [order, article], [order, *[a for o, a in owned if o == order]]])
        if pick.random() < 0.1:
            touched = [*pick.sample(orders, 2), *pick.sample(articles, 2)]
        events.append((pick.choice(STEPS), pick.randint(1, 30) + pick.choice([0, 0.25, 0.5]), pick.choice(["Anna", "Bruno", ""]), sorted(set(touched))))
    events += [("Chiudi", 31 + n / 10, "Anna", [code]) for n, code in enumerate([*orders, *articles]) if pick.random() < 0.8]
    prices = [(code, pick.choice([10, 20, 30.5])) for code in [*orders, *articles] if pick.random() < 0.9]
    return events, owned if pick.random() < 0.5 else [], prices


def _any_rules(pick):
    linked = {"type": "articolo", "every": pick.random() < 0.5}
    own: dict = {"linked": linked}
    if pick.random() < 0.4:
        own = {"object_type": "articolo", "linked": linked | {"type": "ordine"}}
    names = ("ordine · prezzo", "articolo · prezzo")
    column, linked_column = names if "object_type" not in own else names[::-1]
    one, other, until = pick.sample(STEPS, 3)
    low = pick.randint(1, 3)
    return [Rule(**own, **rule) for rule in (
        {"kind": "before", "step": one, "other": other}, {"kind": "after", "step": one, "other": other},
        {"kind": "after", "step": one, "other": other, "within_days": 5}, {"kind": "different_people", "step": one, "other": other},
        {"kind": "not_together", "step": one, "other": other}, {"kind": "not_while", "step": one, "other": other, "until": until},
        {"kind": "not_while", "step": one, "other": other}, {"kind": "linked_count", "minimum": low, "times": low + 1},
        {"kind": "linked_count", "times": low}, {"kind": "linked_count", "step": one, "minimum": 1, "times": low}, {"kind": "with_all", "step": one},
        {"kind": "linked_amount", "amount": {"column": column, "linked_column": linked_column, "total": pick.choice(["at_most", "equal", "at_least"]),
                                             "tolerance_percent": pick.choice([0, 20])}},
    )] + [Rule(kind="not_while", step=one, other=other, until=until, object_type=own.get("object_type"))]


def _second_version(events, links, prices):
    kind = {"o": "ordine", "a": "articolo"}
    seconds = 86_400
    return database(Log(
        [(name, day * seconds, day * seconds, person, [(kind[code[0]], code) for code in touched]) for name, day, person, touched in events],
        [((kind[one[0]], one), (kind[other[0]], other)) for one, other in links],
        [(kind[code[0]], code, f"{kind[code[0]]} · prezzo", price) for code, price in prices],
    ))


@pytest.mark.parametrize("block", range(5))
def test_random_logs_agree_with_the_sql_version(block):
    """250 log, 13 regole l'uno: chi e' in violazione per DeliR lo e' per SQL, e nessuna violazione di SQL passa per rispettata."""
    said, doubted = 0, 0
    for seed in range(block * 50, block * 50 + 50):
        log = _anything(seed)
        prepared, second = _prepared(*log), _second_version(*log)
        for rule in _any_rules(random.Random(seed + 10_000)):
            report = questions.check_rules(prepared, rules=[rule], closed_by=["Chiudi"], endings=ENDINGS)
            if report.results[0].problem:
                continue
            found = _check(prepared, rule)
            theirs = violations(second, rule.model_dump(), own=rule.object_type or "ordine", closing=["Chiudi"])
            violated = {code for code, case in found.items() if case.outcome == "violated"}
            unknown = {code for code, case in found.items() if case.outcome == "unknown"}
            assert violated <= theirs, (seed, rule, violated - theirs)
            assert theirs <= violated | unknown, (seed, rule, theirs - violated - unknown)
            # Ogni dubbio ha il suo motivo, e i motivi sono solo questi.
            assert all(found[code].reason in ("cut_at_start", "still_open", "same_time", "no_person", "no_value", "unclear_link") for code in unknown)
            said, doubted = said + len(violated), doubted + len(theirs - violated)
    assert said > 5 * doubted


@pytest.mark.parametrize("seed", range(20))
def test_planted_violations_are_all_found_and_nothing_else(seed):
    """Ordini tutti in regola tranne quelli guastati apposta, uno per forma."""
    pick = random.Random(seed)
    events, links, prices = [], [], []
    names = ["late", "same_person", "both", "in_state", "split", "too_many", "amount"]
    planted = {}
    for number in range(60):
        order, day = f"o{number}", pick.randint(0, 200)
        fault = planted[order] = pick.choice(names) if pick.random() < 0.3 else None
        articles = [f"a{number}_{at}" for at in range(5 if fault == "too_many" else pick.randint(1, 4))]
        links += [(order, article) for article in articles]
        prices += [(article, 10) for article in articles] + [(order, 10 * len(articles) + (7 if fault == "amount" else 0))]
        events.append(("Ordina", day, "Anna", [order, *articles]))
        bad = pick.choice(articles)
        for article in articles:
            events.append(("Preleva", day + (9 if fault == "late" and article == bad else 1), "Anna" if fault == "same_person" and article == bad else "Bruno", [article]))
            events.append(("Blocca", day + 2, "Bruno", [article]))
            if not (fault == "in_state" and article == bad):
                events.append(("Sblocca", day + 3, "Bruno", [article]))
        if fault == "both":
            events.append(("Annulla", day + 4, "Bruno", [bad]))
        events.append(("Spedisci", day + 5, "Carla", [order, *(articles[:-1] if fault == "split" else articles)]))
        events.append(("Chiudi", day + 10, "Carla", [order, *articles]))
    events.append(("Annulla", 1, "Bruno", ["a999"]))
    prepared = _prepared(events, links, prices)
    amount = {"column": "ordine · prezzo", "linked_column": "articolo · prezzo", "total": "equal"}
    for name, rule in {
        "late": {"kind": "before", "step": "Preleva", "other": "Spedisci"}, "same_person": {"kind": "different_people", "step": "Ordina", "other": "Preleva"},
        "both": {"kind": "not_together", "step": "Spedisci", "other": "Annulla"}, "split": {"kind": "with_all", "step": "Spedisci"},
        "in_state": {"kind": "not_while", "step": "Spedisci", "other": "Blocca", "until": "Sblocca"},
        "too_many": {"kind": "linked_count", "minimum": 1, "times": 4}, "amount": {"kind": "linked_amount", "amount": amount},
    }.items():
        found = _check(prepared, Rule(linked=ARTICLES, **rule))
        assert {code for code, case in found.items() if case.outcome == "violated"} == {code for code, fault in planted.items() if fault == name}, name
