"""Oggetti insoliti con il loro motivo, e che cosa si accompagna a un esito senza chiamarlo causa."""

from __future__ import annotations

import random

import pytest

from backend.eventlog import questions
from backend.eventlog.associations import Outcome
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.rules import Rule
from backend.eventlog.workbench import Prepared
from scripts.anomaly_reference import KINDS, LIMIT, generated, one_counted, orders, shows
from tests.eventlog.test_changes import _prepared

STEPS = ("Apri", "Controlla", "Approva", "Invia", "Chiudi")
_HOUR = 3600.0


def _log(changed: dict[int, list[tuple[str, float, str]]], count: int = 400) -> Prepared:
    """Quattrocento pratiche uguali, tranne quelle date: attivita', ore dalla precedente, persona."""
    draw, rows = random.Random(4), []
    for number in range(count):
        at = number * 3.0
        usual = [(step, 0.0 if step == "Apri" else 4 + draw.random() * 4, "Anna" if step != "Approva" else "Dora") for step in STEPS]
        for step, wait, who in changed.get(number, usual):
            at += wait
            rows.append((f"c{number}", step, at, who, "x"))
    return _prepared(rows)


def _told(*names: str) -> list[tuple[str, float, str]]:
    return [(name, 0.0 if at == 0 else 5.0, "Anna" if name != "Approva" else "Dora") for at, name in enumerate(names)]


def _reasons(prepared: Prepared, one: str):
    return {found.object: found.reasons for found in questions.anomalies(prepared).found}.get(one, ())


@pytest.mark.parametrize(("story", "kind", "name", "event"), [
    (_told("Apri", "Approva", "Invia", "Chiudi"), "missing", "Controlla", "Apri"),
    (_told("Apri", "Controlla", "Approva", "Reclamo", "Invia", "Chiudi"), "activity", "Reclamo", "Reclamo"),
    (_told("Apri", "Controlla", "Approva", "Controlla", "Invia", "Chiudi"), "repeat", "Controlla", "Controlla"),
    (_told("Apri", "Invia", "Controlla", "Approva", "Chiudi"), "early", "Invia", "Invia"),
    ([*_told(*STEPS[:3]), ("Invia", 900.0, "Anna"), ("Chiudi", 5.0, "Anna")], "wait", "Invia", "Invia"),
    ([*_told(*STEPS[:3]), ("Invia", 5.0, "Dora"), ("Chiudi", 5.0, "Anna")], "performer", "Invia", "Invia"),
])
def test_one_unusual_object_and_the_event_that_shows_it(story, kind, name, event):
    prepared = _log({200: story})
    report = questions.anomalies(prepared)
    assert [one.object for one in report.found] == ["c200"]
    first = report.found[0].reasons[0]
    assert (first.kind, first.name) == (kind, name) and 0 < first.seen < first.among * 0.02
    [shown] = [one for one in prepared.mapped()[0].events if one.source_row == first.row]
    assert (shown.case_id, shown.activity) == ("c200", event)


def test_an_unusual_performer_is_one_signal_even_when_it_happens_twice():
    twice = [("Apri", 0.0, "Anna"), ("Controlla", 5.0, "Dora"), ("Approva", 5.0, "Dora"), ("Controlla", 5.0, "Dora"), ("Invia", 5.0, "Anna"), ("Chiudi", 5.0, "Anna")]
    assert [reason.kind for reason in _reasons(_log({200: twice}), "c200")].count("performer") == 1


def test_an_open_object_did_not_skip_anything():
    prepared = _log({399: _told("Apri", "Controlla")})
    assert questions.anomalies(prepared).found == () and questions.anomalies(prepared).concluded == 399


def test_a_rare_but_regular_path_is_not_unusual():
    prepared = _log({number: _told("Apri", "Controlla", "Escala", "Approva", "Invia", "Chiudi") for number in range(0, 400, 25)})
    assert questions.anomalies(prepared).found == ()


def test_few_objects_have_no_usual():
    assert questions.anomalies(_log({3: _told("Apri", "Chiudi")}, count=20)).found == ()


def test_planted_anomalies_are_found_with_their_event():
    prepared, lives = generated(77, planted=True)
    found = {one.object: one.reasons for one in questions.anomalies(prepared, closed_by=(lives[0].steps[-1].name,)).found}
    planted = {life.code: life.planted for life in lives if life.planted and shows(life, prepared)}
    kinds = {row.source_row: row.case_id for row in prepared.mapped()[0].events}
    hit = [one for one in planted if one in found]
    assert len(hit) >= len(planted) * 0.85 and len(found) <= len(planted) * 1.1
    assert sum(found[one][0].kind in KINDS[planted[one][0]] for one in hit) >= len(hit) * 0.9
    assert all(kinds[reason.row] == one for one in found for reason in found[one] if reason.row is not None)


def _roles(report):
    return {(one.factor.kind, one.factor.name, one.factor.value): one for one in report.found}


def test_the_cause_stays_and_its_companion_is_explained():
    found = _roles(questions.associations(orders(3, "column"), outcome=Outcome("duration", seconds=LIMIT), closed_by=("Consegna",)))
    cause, friend, after = found["value", "fornitore", "estero"], found["value", "magazzino", "nord"], found["activity", "Reclamo", ""]
    assert (cause.role, friend.role, friend.other, after.role) == ("possible", "explained", cause.factor, "after")
    # Associata si', e di molto; a parita' della causa non resta quasi niente.
    assert friend.difference > 0.1 and abs(friend.adjusted) < 0.1 < abs(cause.adjusted)
    assert cause.margin[0] < cause.difference < cause.margin[1] and cause.examples


def test_a_characteristic_that_comes_first_may_act_through_another():
    """Il canale porta alla verifica, e la verifica ritarda: il canale non si scarta."""
    draw, rows = random.Random(6), []
    for number in range(900):
        web = draw.random() < 0.4
        checked = draw.random() < (0.8 if web else 0.1)
        at = number * 5.0
        story = [("Apri", 0.0), *([("Verifica", 3.0)] if checked else []), ("Chiudi", 10 + draw.random() * 20 + (40 if checked else 0))]
        for step, wait in story:
            at += wait
            rows.append((f"c{number}", step, at, "", "web" if web else "negozio"))
    found = _roles(questions.associations(_prepared(rows), outcome=Outcome("duration", seconds=36 * _HOUR), closed_by=("Chiudi",)))
    assert found["activity", "Verifica", ""].role == "possible"
    channel = found["value", "tipo", "web"]
    assert channel.role == "through" and channel.other == found["activity", "Verifica", ""].factor and ("value", "tipo", "negozio") not in found


def test_nothing_is_said_when_nothing_is_associated():
    report = questions.associations(orders(2, None), outcome=Outcome("duration", seconds=LIMIT), closed_by=("Consegna",))
    assert report.found == () and report.looked_at > 10 and report.with_outcome > 10


def test_other_outcomes():
    prepared = orders(3, "column")
    late = questions.associations(prepared, outcome=Outcome("duration"), closed_by=("Consegna",))
    assert late.outcome.seconds and 0.15 < late.with_outcome / late.objects < 0.35
    complaint = questions.associations(prepared, outcome=Outcome("activity", activity="Reclamo"), closed_by=("Consegna",))
    assert _roles(complaint)["value", "fornitore", "estero"].role == "possible"
    assert not any(one.factor.name == "Reclamo" for one in complaint.found)
    rule = Rule(kind="completed_within", within_days=10)
    broken = questions.associations(prepared, outcome=Outcome("rule", rule=rule), closed_by=("Consegna",))
    assert _roles(broken)["value", "fornitore", "estero"].role == "possible"
    odd = questions.associations(prepared, outcome=Outcome("anomaly"), closed_by=("Consegna",))
    assert odd.with_outcome == len([one for one in questions.anomalies(prepared, closed_by=("Consegna",)).found])


def test_impossible_choices():
    prepared = orders(3, None)
    with pytest.raises(UnknownObjectType):
        questions.anomalies(prepared, object_type="pacco")
    with pytest.raises(UnknownObjectType):
        questions.associations(prepared, outcome=Outcome("duration"), object_type="pacco")
    for outcome in (Outcome("activity", activity="Volare"), Outcome("rule"), Outcome("rule", rule=Rule(kind="must_happen", step="Volare"))):
        with pytest.raises(UnknownChoice):
            questions.associations(prepared, outcome=outcome)


def test_the_same_numbers_in_sql():
    numbers, different = one_counted(1)
    assert numbers > 5 and different == 0
