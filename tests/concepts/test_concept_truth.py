"""Il metro della lettura: la verita' dei casi sta davvero nelle interviste, e il punteggio vede gli errori."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from backend.concepts.facts import Fact, meaning, name_key, spoken
from backend.concepts.model import Decision, build
from backend.concepts.reading import ConceptReading, parse
from backend.eventlog.names import same_word
from backend.memory.provenance import exact_span
from scripts.concept_truth import CASES, Score, ideal, score

ALL = sorted(CASES.iterdir())


def truth(case) -> dict:
    return json.loads((case / "verita.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", ALL, ids=lambda one: one.name)
def test_the_truth_is_written_in_the_interviews_and_the_forbidden_is_not(case):
    text = spoken(" ".join(one.read_text(encoding="utf-8") for one in (case / "sources").glob("*.md")))
    expected = truth(case)
    for name in (*expected["objects"], *expected["optional_objects"]):
        assert all(any(same_word(word, other) for other in text) for word in meaning(name) if len(word) > 3), name
    known = {name_key(name) for name in expected["objects"]}
    assert all({name_key(one), name_key(other)} <= known for one, other, _ in expected["links"])
    assert not {tuple(one) for one in expected["links"]} & {tuple(one) for one in expected["forbidden_links"]}


def test_the_ideal_reading_is_perfect_and_every_quote_is_in_its_interview():
    case = CASES / "officina_ricambi"
    said = ideal(case)
    assert score(build(said, []), truth(case)) == Score(1, 1, 1, 1, ())
    for one in said:
        assert exact_span(one.quote, (case / "sources" / one.source).read_text(encoding="utf-8")), one.quote
    # Passa anche dai controlli sul testo: nessun fatto dell'ideale verrebbe scartato.
    answer = ConceptReading.model_validate({"facts": [
        {"statement": n, "kind": fact.kind, "object": fact.object, "name": fact.name, "quantity": fact.quantity, "detail": fact.detail}
        for n, one in enumerate(said) for fact in one.facts
    ]})
    assert list(parse(answer, said).values()) == [one.facts for one in said]


def test_the_score_sees_what_is_wrong():
    case = CASES / "officina_ricambi"
    wrong = [
        Fact(kind="object", object="nota di credito"), Fact(kind="link", object="ordine", name="fattura", quantity="many"),
        Fact(kind="object", object="commessa"),
    ]
    now = datetime(2026, 12, 25, tzinfo=UTC)
    found = score(build(ideal(case), [Decision(str(n), one, True, now) for n, one in enumerate(wrong)]), truth(case))
    assert found.forbidden == ("nota di credito", "ordine -> fattura: many")
    assert (found.objects_recall, found.objects_precision) == (1, 6 / 8)
    assert found.links_recall == 5 / 6
