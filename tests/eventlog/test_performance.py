"""I tempi a oggetti: un esempio contato a mano, parita' con il motore dei KPI, log a caso contro la seconda versione in SQL."""

import json
import random
from datetime import UTC, date, datetime, timedelta

import pytest

from backend.eventlog import questions
from backend.eventlog.comparisons import compare_groups
from backend.eventlog.kpi import summarize
from backend.eventlog.linked import ACTIVITY, TIMESTAMP
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.object_rules import Views
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.readers import read_table
from backend.eventlog.rules import Rule
from backend.eventlog.workbench import Prepared
from scripts.object_rules_reference import Log, database, derive_links
from scripts.performance_reference import as_read, delays_again, differences, first_version, late_objects, second_version, window

START = datetime(2026, 1, 5, tzinfo=UTC)  # lunedi'
KIND = {"o": "ordine", "a": "articolo", "c": "cliente"}
HOUR = 3600
ENDINGS = {"articolo": ["Chiudi"]}


def _prepared(events, links=(), starts=True, case="ordine"):
    """``events``: (attività, ora d'inizio o None, ora di fine, persona, [codici])."""
    linked: dict[str, list[str]] = {}
    for one, other in links:
        linked.setdefault(one, []).append(other)
    codes = sorted({code for *_, touched in events for code in touched} | {code for link in links for code in link})
    names = ["persona", *(["inizio"] if starts else [])]

    def moment(hours):
        return (START + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")

    file = {
        "objectTypes": [{"name": name, "attributes": []} for name in KIND.values()],
        "eventTypes": [{"name": name, "attributes": [{"name": one, "type": "string"} for one in names]} for name in sorted({event[0] for event in events})],
        "objects": [{"id": code, "type": KIND[code[0]], "relationships": [{"objectId": other, "qualifier": ""} for other in linked.get(code, ())]} for code in codes],
        "events": [
            {
                "id": f"e{at}", "type": name, "time": moment(end),
                "attributes": [*([{"name": "persona", "value": who}] if who else []), *([{"name": "inizio", "value": moment(begin)}] if begin is not None and starts else [])],
                "relationships": [{"objectId": code, "qualifier": ""} for code in touched],
            }
            for at, (name, begin, end, who, touched) in enumerate(events)
        ],
    }
    table = read_table("log.json", json.dumps(file).encode())
    mapping = ColumnMapping(
        case_id=(case,), activity=(ACTIVITY,), resource="persona",
        **({"start": "inizio", "end": TIMESTAMP} if starts else {"timestamp": TIMESTAMP}),
        timestamps=TimestampFormat(timezone="UTC"),
    )
    return Prepared(table, mapping, *apply_mapping(table, mapping))


#: Un ordine con due articoli: il primo pronto alle 3, il secondo alle 8; la spedizione comincia alle 10.
ORDER = [
    ("Ordina", 0, 1, "Anna", ["o1", "a1", "a2"]),
    ("Preleva", 2, 3, "Bruno", ["a1"]),
    ("Preleva", 5, 8, "Bruno", ["a2"]),
    ("Spedisci", 10, 12, "Carla", ["o1", "a1", "a2"]),
    ("Chiudi", 12, 13, "Anna", ["o1", "a1", "a2"]),
]


def _hours(spread):
    return spread and (spread.cases, spread.typical / HOUR, spread.average / HOUR)


def test_one_order_counted_by_hand():
    found = questions.performance(_prepared(ORDER), closed_by=["Chiudi"], endings=ENDINGS)
    order, article = found.types
    assert (order.name, order.is_case, article.name) == ("ordine", True, "articolo")
    assert _hours(order.duration) == (1, 13, 13) and order.duration_basis == "measured"
    # L'ordine aspetta dalle 1 alle 10, e fino alle 8 mancava il secondo articolo.
    assert _hours(order.waiting) == (1, 9, 9) and order.waiting_basis == "derived"
    assert _hours(order.processing) == (1, 4, 4)
    assert _hours(order.for_others) == (1, 7, 7) and order.waited_for_others == 1
    # Il primo articolo e' pronto alle 3 e aspetta il secondo fino alle 8; il secondo non aspetta nessuno.
    assert _hours(article.waiting) == (2, (1 + 7 + 4 + 2) / 2, (1 + 7 + 4 + 2) / 2)
    assert _hours(article.for_others) == (2, 2.5, 2.5) and article.waited_for_others == 1

    shipping, closing = found.meetings
    assert (shipping.activity, shipping.events) == ("Spedisci", 1)
    assert _hours(shipping.synchronization) == (1, 7, 7)
    of_order, of_article = shipping.arrivals
    assert (of_order.last, of_order.pooling) == (0, None)
    assert _hours(of_article.pooling) == (1, 5, 5)
    assert of_article.last == 1 and _hours(of_article.delay) == (1, 7, 7)
    assert closing.activity == "Chiudi" and closing.synchronization.average == 0

    # Cinque lavori, non undici.
    assert (found.work.events, found.work.repeated, found.work.seconds, found.work.repeated_seconds) == (5, 6, 8 * HOUR, 8 * HOUR)
    assert {one.name: one.busy for one in found.resources} == {"Anna": 2 * HOUR, "Bruno": 4 * HOUR, "Carla": 2 * HOUR}
    assert found.step == "day"
    assert [(one.since, one.started, one.concluded, one.open) for one in found.flow["articolo"].periods] == [(date(2026, 1, 5), 2, 2, 0)]


def test_without_starts_waiting_and_work_are_not_measured():
    found = questions.performance(_prepared(ORDER, starts=False), closed_by=["Chiudi"], endings=ENDINGS)
    order = found.types[0]
    assert order.waiting is None and order.processing is None and found.work.seconds is None
    assert _hours(order.duration) == (1, 12, 12) and order.duration_basis == "derived"
    # Chi aspettava chi si vede anche dalle sole fini.
    assert _hours(order.for_others) == (1, 7, 7)
    assert all(one.busy is None and one.utilization is None for one in found.resources)


def test_only_some_starts_measure_only_the_objects_that_have_them_all():
    events = [*ORDER, ("Ordina", None, 20, "Anna", ["o2"]), ("Chiudi", 21, 22, "Anna", ["o2"])]
    found = questions.performance(_prepared(events), closed_by=["Chiudi"], endings=ENDINGS)
    order = found.types[0]
    assert order.duration.cases == 2 and order.waiting.cases == order.processing.cases == 1
    assert order.duration_basis == "derived"
    assert next(one for one in found.resources if one.name == "Anna").busy is None


def test_overlapping_work_is_counted_once_and_utilization_needs_hours():
    events = [("Ordina", 8, 12, "Anna", ["o1"]), ("Ordina", 10, 14, "Anna", ["o2"]), ("Chiudi", 32, 34, "Anna", ["o1", "o2"])]
    monday_to_friday = [(day * 24 * HOUR + 9 * HOUR, day * 24 * HOUR + 17 * HOUR) for day in range(5)]
    without = questions.performance(_prepared(events)).resources[0]
    assert (without.events, without.days, without.busy, without.overlapping) == (3, 2, 8 * HOUR, 2 * HOUR)
    assert without.utilization is None and without.outside is None
    anna = questions.performance(_prepared(events), hours=monday_to_friday).resources[0]
    # Dalle 8 di lunedi' alle 10 di martedi' l'orario ha 8 + 1 ore; dentro ha lavorato dalle 9 alle 14 e dalle 9 alle 10.
    assert anna.utilization == pytest.approx(6 / 9) and anna.outside == 2 * HOUR


def test_an_object_that_lives_through_the_whole_log_does_not_make_the_others_wait():
    events = []
    for number in range(40):
        day = number * 24
        events += [("Ordina", day, day + 1, "Anna", [f"o{number}", "c1"]), ("Chiudi", day + 30, day + 31, "Anna", [f"o{number}", "c1"])]
    found = questions.performance(_prepared(events))
    assert found.always == ("cliente",) and [one.name for one in found.types] == ["ordine"] and not found.meetings
    # Il consulente puo' volerlo lo stesso.
    chosen = questions.performance(_prepared(events), types=["ordine", "cliente"])
    assert [one.name for one in chosen.types] == ["ordine", "cliente"] and chosen.always == () and chosen.meetings
    with pytest.raises(UnknownObjectType):
        questions.performance(_prepared(events), types=["fattura"])


def test_an_object_with_a_date_far_from_the_log_is_said_and_not_drawn():
    """Un documento del 1993 non allunga la serie di trent'anni e non sparisce in silenzio."""
    events = [("Ordina", number * 24, number * 24 + 1, "", [f"o{number}"]) for number in range(300)]
    found = questions.performance(_prepared([("Ordina", -33 * 365 * 24, -33 * 365 * 24 + 1, "", ["o999"]), *events]))
    flow = found.flow["ordine"]
    assert flow.outside == 1 and sum(one.started for one in flow.periods) == 300 and flow.periods[0].since.year >= 2025


def test_delays_between_linked_objects():
    events = [
        ("Ordina", 0, 1, "", ["o1"]), ("Ordina", 0, 1, "", ["o2"]), ("Ordina", 0, 1, "", ["o3"]), ("Ordina", 5, 6, "", ["o4"]),
        ("Preleva", 2, 3, "", ["a1"]), ("Preleva", 5, 8, "", ["a2"]), ("Preleva", 1, 2, "", ["a3"]), ("Preleva", 1, 2, "", ["a5"]), ("Blocca", 1, 2, "", ["a4"]),
    ]
    links = [("o1", "a1"), ("o1", "a2"), ("o2", "a3"), ("o2", "a4"), ("o4", "a5")]
    found = questions.delays(_prepared(events, links), object_type="ordine", first="Ordina", linked_type="articolo", then="Preleva")
    assert (found.objects, found.alone, found.unclear, found.missing, found.reversed) == (4, 1, 0, 1, 1)
    assert _hours(found.pairs)[0] == 3 and _hours(found.pairs)[1] == 2
    # Di o2 un articolo non e' mai arrivato: fino all'ultimo si misura solo o1.
    assert _hours(found.whole) == (1, 7, 7)
    assert [(one.one, one.other, one.seconds / HOUR) for one in found.slowest] == [("o1", "a2", 7), ("o1", "a1", 2), ("o2", "a3", 1)]
    for wrong in ({"linked_type": "ordine"}, {"then": "Ordina"}, {"first": "Blocca"}):
        with pytest.raises(ValueError):
            questions.delays(_prepared(events, links), **{"object_type": "ordine", "first": "Ordina", "linked_type": "articolo", "then": "Preleva", **wrong})


@pytest.mark.parametrize(("days", "expected"), [
    (1, {"a1": ("violated", "late"), "a2": ("violated", "overdue"), "a3": ("violated", "overdue")}),
    (3, {"a1": ("violated", "late"), "a2": ("violated", "overdue"), "a3": ("unknown", "still_open")}),
    (20, {"a1": ("respected", None), "a2": ("unknown", "still_open"), "a3": ("unknown", "still_open")}),
])
def test_the_whole_duration_has_a_limit(days, expected):
    """Un articolo aperto gia' oltre il limite e' in ritardo; entro il limite non e' conforme, non si sa."""
    day = 24
    events = [
        ("Ordina", 0, 1, "", ["o1", "a1", "a2"]), ("Chiudi", 4 * day, 4 * day + 1, "", ["a1"]),
        ("Ordina", 8 * day, 8 * day + 1, "", ["o1", "a3"]), ("Blocca", 10 * day, 10 * day, "", ["o1"]),
    ]
    views = Views(_prepared(events), ["Chiudi"], ENDINGS)
    found = dict(views.verdicts(Rule(kind="completed_within", within_days=days, object_type="articolo")))
    assert {code: (one.outcome, one.reason) for code, one in found.items()} == expected
    assert all(one.rows for one in found.values() if one.outcome != "unknown")


@pytest.mark.parametrize("wrong", [{}, {"within_days": 3, "step": "Ordina"}, {"within_days": 3, "other": "Chiudi"}, {"within_days": 0}])
def test_the_whole_duration_wants_only_days(wrong):
    with pytest.raises(ValueError):
        Rule(kind="completed_within", **wrong)


STEPS = ["Preleva", "Controlla", "Blocca", "Spedisci"]


def _anything(seed, starts):
    pick = random.Random(seed)
    orders, articles = [f"o{n}" for n in range(pick.randint(2, 6))], [f"a{n}" for n in range(pick.randint(2, 8))]
    owned = [(pick.choice(orders), article) for article in articles]

    def event(name, end, touched):
        begin = end - pick.choice([0, 0.5, 2, 9]) if starts == "all" or (starts == "some" and pick.random() < 0.7) else None
        return name, begin, end, pick.choice(["Anna", "Bruno", ""]), sorted(set(touched))

    events = [event("Ordina", pick.randint(0, 72), [order]) for order in orders]
    for _ in range(pick.randint(8, 40)):
        order, article = pick.choice(owned)
        touched = pick.choice([[order], [article], [order, article], [order, *[a for o, a in owned if o == order]]])
        events.append(event(pick.choice(STEPS), pick.randint(10, 900) + pick.choice([0, 0.25]), touched))
    events += [event("Chiudi", 950 + n, [code]) for n, code in enumerate([*orders, *articles]) if pick.random() < 0.8]
    return events, owned if pick.random() < 0.5 else []


def _again(events, links):
    base = START.timestamp()
    return database(Log(
        [(name, None if begin is None else base + begin * HOUR, base + end * HOUR, who, [(KIND[code[0]], code) for code in touched]) for name, begin, end, who, touched in events],
        [((KIND[one[0]], one), (KIND[other[0]], other)) for one, other in links],
    ))


@pytest.mark.parametrize("block", range(5))
def test_random_logs_agree_with_the_sql_version(block):
    """300 log, con gli inizi su tutti gli eventi, su qualcuno o su nessuno."""
    waited = 0
    for seed in range(block * 60, block * 60 + 60):
        log = _anything(seed, ("all", "some", "none")[seed % 3])
        prepared, second = _prepared(*log), _again(*log)
        found = questions.performance(prepared, closed_by=["Chiudi"], endings=ENDINGS, types=["ordine", "articolo"])
        mine, theirs = first_version(found), second_version(second, ["ordine", "articolo"], {one.name: one.closed_by for one in found.types}, found.step, window(found))
        # Le ore di chi ha un lavoro senza inizio in DeliR mancano: in SQL sono solo una parte.
        theirs["busy"] = {name: hours for name, hours in theirs["busy"].items() if name in mine["busy"]}
        assert differences(mine, theirs) == [], seed
        waited += sum(one.waited_for_others for one in found.types)

        derive_links(second, "ordine", "articolo")
        for then in STEPS:
            asked = {"object_type": "ordine", "first": "Ordina", "linked_type": "articolo", "then": then}
            try:
                answer = questions.delays(prepared, **asked)
            except ValueError:
                continue
            assert differences(
                {"pairs": as_read(answer.pairs), "reversed": answer.reversed, "missing": answer.missing, "whole": as_read(answer.whole)},
                delays_again(second, one="ordine", first="Ordina", other="articolo", then=then),
            ) == [], (seed, then)

        views = Views(prepared, ["Chiudi"], ENDINGS)
        for name in ("ordine", "articolo"):
            closing = views.of(name).closed_by
            violated = {code for code, one in views.verdicts(Rule(kind="completed_within", within_days=20, object_type=name)) if one.outcome == "violated"}
            assert violated == late_objects(second, name, closing, 20), (seed, name)
    assert waited > 50


@pytest.mark.parametrize("seed", range(30))
def test_one_object_type_gives_the_numbers_of_the_kpis(seed):
    """Con tutte le attività conclusive ogni caso e' concluso, come nei KPI."""
    events, _ = _anything(seed, "all" if seed % 2 else "none")
    prepared = _prepared([(name, begin, end, who, [code for code in touched if code[0] == "o"]) for name, begin, end, who, touched in events])
    log, mapping, _ = prepared.mapped()
    found = questions.performance(prepared, closed_by=log.activities(), types=["ordine"]).types[0]
    known = summarize(log)
    for mine, theirs in ((found.duration, known["cycle"]), (found.waiting, known["waiting"]), (found.processing, known["processing"])):
        assert (mine is None) == (theirs is None)
        if mine is not None:
            assert mine.average == pytest.approx(theirs["avg"], abs=1e-6)
    # E con le conclusioni vere, quelli dei confronti.
    compared = compare_groups(log, prepared.table, mapping, closed_by=["Chiudi"])
    again = questions.performance(prepared, closed_by=["Chiudi"], types=["ordine"]).types[0]
    assert again.concluded == compared.concluded and again.closed_by == compared.closed_by
