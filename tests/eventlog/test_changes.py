"""Quando e che cosa cambia nel processo, due periodi a confronto, e chi esegue il lavoro."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import pytest

from backend.eventlog import questions
from backend.eventlog.changes import TooFewObjects
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.performers import Performers, performers, proposed
from backend.eventlog.readers import read_table
from backend.eventlog.workbench import Prepared
from scripts.change_reference import KINDS, generated, matched, names_it, true_changes

START = datetime(2026, 1, 5, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _prepared(rows, **mapping) -> Prepared:
    """``rows``: (caso, attività, ore di fine, persona, tipo)."""
    lines = ["caso;attività;fine;persona;tipo", *(f"{case};{step};{START + HOUR * end:%Y-%m-%d %H:%M:%S};{who};{kind}" for case, step, end, who, kind in rows)]
    table = read_table("log.csv", "\n".join(lines).encode())
    chosen = ColumnMapping.model_validate({
        "case_id": ["caso"], "activity": ["attività"], "end": "fine", "resource": "persona", "timestamps": {"timezone": "UTC"}, **mapping,
    })
    return Prepared(table, chosen, *apply_mapping(table, chosen))


@pytest.mark.parametrize("kind", KINDS)
def test_one_change_is_dated_and_named(kind):
    prepared, turn = generated(7, kind)
    [change] = questions.changes(prepared).changes
    assert abs(change.at - turn) < timedelta(days=6)
    first = change.differences[0]
    assert names_it(kind, first) and first.supported and first.examples
    assert change.before.objects + change.after.objects == questions.changes(prepared).objects


def test_nothing_changes_and_nothing_is_said():
    prepared, _ = generated(3, None)
    found = questions.changes(prepared)
    assert found.changes == () and found.recent > 0 and found.watched
    assert found.choices == ("Ordine", "Articolo")


def test_growing_volumes_are_not_a_change_of_the_process():
    draw = random.Random(1)
    rows, at = [], 0.0
    for number in range(900):
        at += 24 / (2 + number / 60)
        rows += [(f"c{number}", "Apri", at, "", ""), (f"c{number}", "Chiudi", at + 5 + draw.random() * 20, "", "")]
    assert questions.changes(_prepared(rows)).changes == ()


def test_too_few_objects_are_said_not_judged():
    found = questions.changes(_prepared([(f"c{number}", step, number * 24 + at, "", "") for number in range(20) for at, step in enumerate(("Apri", "Chiudi"))]))
    assert found.changes == () and found.watched is None


def test_only_objects_seen_long_enough_are_compared():
    """Gli ultimi casi, ancora senza chiusura, non sono un processo che ha smesso di chiudere."""
    rows = []
    for number in range(400):
        rows.append((f"c{number}", "Apri", number * 6, "", ""))
        if number * 6 + 240 <= 400 * 6:
            rows.append((f"c{number}", "Chiudi", number * 6 + 240, "", ""))
    found = questions.changes(_prepared(rows), closed_by=("Chiudi",))
    assert found.changes == () and found.recent == pytest.approx(40, abs=2)


def test_two_periods_say_what_the_numbers_support():
    prepared, turn = generated(11, "slower")
    day = turn.date()
    found = questions.compare_periods(prepared, first=(None, day - timedelta(days=1)), second=(day, None))
    first = found.differences[0]
    assert (first.sign.kind, first.sign.name, first.supported) == ("wait", "Prepara", True)
    assert first.margin is not None and 0 < first.margin[0] < first.after - first.before < first.margin[1]
    assert any(not one.supported for one in found.differences)
    # Piu' lenti, meno ordini arrivano in fondo entro il tempo osservato: nessuna attivita' puo' risultare piu' frequente.
    assert all(one.after < one.before for one in found.differences if one.supported and one.sign.kind == "activity")
    assert found.first.until < day <= found.second.since and found.first_rate > 0


def test_a_duration_beyond_the_observation_is_not_a_measure():
    """Nel secondo tratto sei casi su dieci non chiudono: la durata mediana e' solo «oltre»."""
    draw = random.Random(2)
    rows = []
    for number in range(600):
        rows.append((f"c{number}", "Apri", number * 8, "", ""))
        if number < 300 or number % 10 >= 6:
            rows.append((f"c{number}", "Chiudi", number * 8 + 20 + draw.random() * 9, "", ""))
    found = questions.compare_periods(_prepared(rows), closed_by=("Chiudi",), first=(None, date(2026, 4, 14)), second=(date(2026, 4, 15), None))
    [duration] = [one for one in found.differences if one.sign.kind == "duration"]
    assert duration.supported and duration.before == pytest.approx(24.5 * 3600, abs=3600)
    assert duration.after is None and duration.margin is None


def test_periods_need_enough_objects():
    prepared, turn = generated(11, None)
    with pytest.raises(TooFewObjects, match="almeno 30"):
        questions.compare_periods(prepared, first=(None, None), second=(turn.date(), turn.date()))
    with pytest.raises(UnknownChoice, match="sovrappongono"):
        questions.compare_periods(prepared, first=(None, turn.date()), second=(turn.date(), None))
    with pytest.raises(UnknownObjectType):
        questions.changes(prepared, object_type="pacco")


#: Due casi: Anna apre, il bot controlla, un'AI propone, Bruno e Anna decidono.
WORK = [
    ("A", "Apri", 0, "Anna", "User"), ("A", "Controlla", 1, "svc-01", "Bot"), ("A", "Proponi", 3, "copilot", "Agent"), ("A", "Decidi", 10, "Bruno", "User"),
    ("B", "Apri", 5, "Anna", "User"), ("B", "Controlla", 6, "svc-01", "Bot"), ("B", "Decidi", 8, "Anna", "User"), ("B", "Archivia", 9, "", ""),
]


def _kinds(report):
    return {one.who: one.events for one in report.kinds}


def test_nobody_is_guessed():
    report = performers(_prepared(WORK), chosen=Performers())
    assert report.column == "persona" and _kinds(report) == {"unknown": 7, "nobody": 1}
    assert {one.name: (one.kind, one.proposed) for one in report.values}["copilot"] == (None, "ai")


def test_the_consultant_says_who_is_who():
    chosen = Performers("tipo", {"User": "person", "Bot": "bot", "Agent": "ai"})
    report = performers(_prepared(WORK), chosen=chosen)
    assert _kinds(report) == {"person": 4, "bot": 2, "ai": 1, "nobody": 1} and sum(_kinds(report).values()) == report.events == 8
    assert {(one.before, one.after): one.times for one in report.handovers} == {("person", "bot"): 2, ("bot", "ai"): 1, ("ai", "person"): 1, ("bot", "person"): 1}
    person = report.kinds[0]
    # Due decisioni: 7 ore dopo la proposta dell'AI, 2 dopo il controllo del bot. Senza inizi la lavorazione non si misura.
    assert person.waiting.cases == 2 and person.waiting.average == 4.5 * 3600 and person.processing is None
    assert sum(sum(one.events.values()) for one in report.periods) == 8


def test_events_dated_far_from_the_log_are_counted_apart():
    """Una data sbagliata di anni non allunga l'andamento, e nessun evento sparisce."""
    rows = [(f"c{number}", "Apri", number, "Anna", "") for number in range(300)] + [("c900", "Apri", -24 * 365 * 40, "Anna", "")]
    report = performers(_prepared(rows), chosen=Performers())
    assert report.events == 301 and report.outside == 1 and sum(sum(one.events.values()) for one in report.periods) == 300


def test_people_of_the_same_kind_also_hand_over():
    chosen = Performers(None, {"Anna": "person", "Bruno": "person", "svc-01": "bot"})
    rows = [("A", "Apri", 0, "Anna", ""), ("A", "Verifica", 1, "Bruno", ""), ("A", "Firma", 2, "Bruno", "")]
    [passed] = performers(_prepared(rows), chosen=chosen).handovers
    assert (passed.before, passed.after, passed.times) == ("person", "person", 1)


def test_a_saved_column_that_this_log_does_not_have():
    prepared, saved = _prepared(WORK), Performers("ruolo", {"Bot": "bot"})
    assert performers(prepared, chosen=saved, saved=True).column == "persona"
    with pytest.raises(UnknownChoice):
        performers(prepared, chosen=saved)
    assert questions.changes(prepared, performers=saved).changes == ()


def test_work_that_goes_to_bots_is_a_change_of_the_process():
    draw = random.Random(4)
    rows = []
    for number in range(600):
        bot = number >= 300 and draw.random() < 0.7
        rows += [(f"c{number}", "Apri", number * 8, "Anna", "User"), (f"c{number}", "Controlla", number * 8 + 5 + draw.random() * 9, "x", "Bot" if bot else "User")]
    [change] = questions.changes(_prepared(rows), performers=Performers("tipo", {"User": "person", "Bot": "bot"})).changes
    first = change.differences[0]
    assert (first.sign.kind, first.sign.name, first.before) == ("performer", "bot", 0.0) and first.after == pytest.approx(0.7, abs=0.08)


@pytest.mark.parametrize(("name", "kind"), [
    ("renovate[bot]", "bot"), ("Copilot", "ai"), ("claude[bot]", "ai"), ("BATCH_01", "bot"), ("User", "person"), ("User_1", None), ("Aida Botti", None), ("", None),
])
def test_a_name_only_suggests(name, kind):
    assert proposed(name) == kind


def test_the_yardstick():
    """La misura con cui si giudica il rilevatore: ogni cambiamento vero vale per un trovato solo."""
    assert matched([100, 104, 300], [102, 200], near=5) == [2]
    assert true_changes([("1", []), ("2", []), ("cb1_1", []), ("7", [])]) == [2, 3]
