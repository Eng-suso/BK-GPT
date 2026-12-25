"""Dichiarato contro osservato, con conti fatti a mano (OC-M4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.concepts.comparison import LogObjects, compare
from backend.concepts.facts import Fact, same_name
from backend.concepts.model import ConceptModel, Decision, Side, Statement, agree, build, standing
from backend.concepts.reading import ConceptReading, parse, render
from backend.eventlog.seen_objects import SeenObjects, SeenSide, SeenType

NOW = datetime(2026, 12, 25, tzinfo=UTC)


def said(number: int, text: str, *facts: Fact) -> Statement:
    return Statement(f"s{number}", text, text, True, f"intervista {number}", "", facts)


def chosen(number: int, fact: Fact, *, accepted: bool = True) -> Decision:
    return Decision(f"d{number}", fact, accepted, NOW + timedelta(minutes=number))


def link(one: str, other: str, quantity=None) -> Fact:
    return Fact(kind="link", object=one, name=other, quantity=quantity)


def side(model: ConceptModel, one: str, other: str) -> Side:
    names = {item.key: item.name for item in model.objects}
    return next(s for pair in model.links for s in pair.sides if names[s.object] == one and names[s.other] == other)


@pytest.mark.parametrize(("one", "other", "same"), [
    ("ordine di acquisto", "Ordini d'acquisto", True), ("riga d'ordine", "righe ordine", True), ("pratica", "pratiche", True),
    ("Order", "orders", True), ("delivery", "Deliveries", True), ("Order_ID", "order", True),
    ("conto", "contatto", False), ("ordine", "ordine di lavoro", False), ("SAL", "sala", False), ("caso", "cassa", False),
])
def test_two_names_are_the_same_object_only_when_the_words_are(one, other, same):
    assert same_name(one, other) is same


@pytest.mark.parametrize("broken", [
    {"kind": "link", "object": "ordine"}, {"kind": "object", "object": "ordine", "name": "fattura"},
    {"kind": "object", "object": "ordine", "quantity": "one"}, {"kind": "object", "object": "  "},
    {"kind": "object", "object": "x" * 121}, {"kind": "event", "object": "ordine"},
    {"kind": "object", "object": "ordine", "count": 12},
])
def test_a_fact_with_missing_or_foreign_parts_is_refused(broken):
    with pytest.raises(ValidationError):
        Fact.model_validate(broken)


def test_the_model_joins_what_different_people_say_and_keeps_every_sentence():
    model = build([
        said(1, "Un ordine può avere più consegne", link("ordine", "consegna", "many")),
        said(2, "Gli ordini hanno sempre almeno una consegna", link("ordini", "consegne", "at_least_one")),
        said(3, "L'ordine lo approva il responsabile", Fact(kind="role", object="ordine", name="responsabile", detail="approva")),
    ], [])
    assert [one.name for one in model.objects] == ["ordine", "consegna"]
    assert model.objects[0].other_names == ["ordini"]
    assert [one.id for one in model.objects[0].statements] == ["s1", "s2", "s3"]
    declared = side(model, "ordine", "consegna")
    # Le due frasi vanno d'accordo, e la seconda dice di piu'.
    assert (declared.quantity, declared.disputed) == ("at_least_one", False)
    # Il verso contrario non lo ha detto nessuno.
    assert side(model, "consegna", "ordine").quantity is None


@pytest.mark.parametrize(("one", "other", "together"), [
    ("one", "many", False), ("one", "at_most_one", False), ("at_most_one", "at_least_one", False), ("many", "at_least_one", True), ("one", "one", True),
])
def test_which_quantities_can_hold_together(one, other, together):
    assert agree(one, other) is agree(other, one) is together


def test_two_sources_that_disagree_stay_visible_until_the_consultant_chooses():
    sources = [
        said(1, "Una fattura per ordine, una sola", link("ordine", "fattura", "one")),
        said(2, "Su un ordine arrivano anche tre fatture", link("ordine", "fattura", "many")),
    ]
    open_ = side(build(sources, []), "ordine", "fattura")
    assert open_.disputed and open_.quantity is None
    assert [(one.quantity, one.statement.id) for one in open_.stated] == [("one", "s1"), ("many", "s2")]
    settled = side(build(sources, [chosen(1, link("ordine", "fattura", "many"))]), "ordine", "fattura")
    assert not settled.disputed and settled.quantity == "many" and len(settled.stated) == 2


def test_what_the_consultant_removes_goes_and_comes_back_whole():
    sources = [
        said(1, "x", link("ordine", "fattura", "one"), Fact(kind="activity", object="fattura", name="Registrare la fattura")),
        said(2, "Non si paga senza consegna", Fact(kind="rule", object="fattura")),
        said(3, "Le fatture sopra i mille euro si firmano", Fact(kind="rule", object="fattura")),
    ]
    whole = build(sources, [])
    assert [one.fact.detail for one in whole.objects[0].items if one.kind == "rule"] == [sources[1].text, sources[2].text]
    without = build(sources, [chosen(1, Fact(kind="object", object="fatture"), accepted=False)])
    # La frase nomina ancora l'ordine: quello resta.
    assert [one.name for one in without.objects] == ["ordine"]
    assert without.links == [] and [one.id for one in without.removed] == ["d1"]
    # Una regola si toglie da sola: l'altra resta.
    one_rule = build(sources, [chosen(1, Fact(kind="rule", object="fattura", detail=sources[1].text), accepted=False)])
    assert [one.fact.detail for one in one_rule.objects[0].items if one.kind == "rule"] == [sources[2].text]


def test_two_names_become_one_object_when_the_consultant_says_so():
    sources = [
        said(1, "x", link("SAL", "fattura", "one")),
        said(2, "y", link("commessa", "stato avanzamento lavori", "many")),
    ]
    model = build(sources, [chosen(1, Fact(kind="same", object="stato avanzamento lavori", name="SAL"))])
    assert sorted(one.name for one in model.objects) == ["SAL", "commessa", "fattura"]
    assert side(model, "commessa", "SAL").quantity == "many"
    assert [one.id for one in next(one for one in model.objects if one.name == "SAL").joined] == ["d1"]


def test_the_consultant_can_change_how_a_name_is_written():
    model = build([said(1, "x", Fact(kind="object", object="ordini"))], [chosen(1, Fact(kind="same", object="ordini", name="Ordine"))])
    assert [(one.name, one.other_names) for one in model.objects] == [("Ordine", ["ordini"])]


def test_a_link_without_a_quantity_leaves_the_sources_speaking():
    sources = [said(1, "Una fattura per ordine", link("ordine", "fattura", "one"))]
    assert side(build(sources, [chosen(1, link("ordine", "fattura"))]), "ordine", "fattura").quantity == "one"
    sources.append(said(2, "Anche tre fatture", link("ordine", "fattura", "many")))
    assert side(build(sources, [chosen(1, link("ordine", "fattura"))]), "ordine", "fattura").disputed


def test_a_removed_link_goes_in_both_directions_and_its_objects_stay():
    sources = [said(1, "x", link("ordine", "fattura", "one"), link("fattura", "ordine", "one"))]
    model = build(sources, [chosen(1, link("fattura", "ordine"), accepted=False)])
    assert model.links == [] and sorted(one.name for one in model.objects) == ["fattura", "ordine"]


def test_every_responsibility_of_a_role_is_kept():
    model = build([
        said(1, "x", Fact(kind="role", object="richiesta", name="responsabile", detail="la approva")),
        said(2, "y", Fact(kind="role", object="richiesta", name="responsabile", detail="la chiude")),
    ], [])
    assert [(one.details, len(one.statements)) for one in model.objects[0].items] == [(["la approva", "la chiude"], 2)]


def test_a_very_long_rule_can_be_removed():
    sources = [said(1, "a" * 799 + " " + "b" * 50, Fact(kind="rule", object="fattura"))]
    shown = build(sources, []).objects[0].items[0].fact
    back = Fact.model_validate(shown.model_dump())
    # Tolta la regola, l'oggetto di cui parla la frase resta.
    assert [(one.name, one.items) for one in build(sources, [chosen(1, back, accepted=False)]).objects] == [("fattura", [])]


def test_a_new_choice_replaces_the_ones_taken_under_both_names():
    decisions = [
        chosen(1, link("ordine", "fattura", "one")), chosen(2, link("ordine", "invoice", "many")),
        chosen(3, Fact(kind="same", object="invoice", name="fattura")),
    ]
    now = standing(decisions, link("ordine", "fattura", "at_most_one"), adds=False)
    assert now.shown == decisions[1] and now.replaced == tuple(decisions[:2])


def test_adding_by_hand_brings_back_what_was_removed():
    decisions = [
        chosen(1, Fact(kind="object", object="fornitore"), accepted=False), chosen(2, link("fornitore", "ordine"), accepted=False),
        chosen(3, Fact(kind="object", object="lotto"), accepted=False),
    ]
    now = standing(decisions, link("ordine", "fornitore"), adds=True)
    assert now.shown is None and now.replaced == tuple(decisions[:2])
    # Chi non aggiunge ma corregge deve sapere che un collega ha tolto.
    assert standing(decisions, Fact(kind="object", object="lotto"), adds=False).shown == decisions[2]


def test_joining_in_a_circle_does_not_hang():
    turns = [("a1 uno", "b2 due"), ("b2 due", "c3 tre"), ("c3 tre", "a1 uno")]
    model = build([said(1, "x", Fact(kind="object", object="a1 uno"))],
                  [chosen(n, Fact(kind="same", object=a, name=b)) for n, (a, b) in enumerate(turns)])
    assert len(model.objects) == 1


def test_the_consultant_can_write_the_model_without_any_source():
    model = build([], [chosen(1, link("ordine", "consegna", "many")), chosen(2, Fact(kind="object", object="reclamo"))])
    assert sorted(one.name for one in model.objects) == ["consegna", "ordine", "reclamo"]
    assert all(one.statements == [] for one in model.objects)


# --------------------------------------------------------------------------- #
# Davanti ai dati
# --------------------------------------------------------------------------- #

#: 10 ordini: 7 con una fattura, 2 con due, 1 senza. Ogni fattura ha un ordine.
SEEN = SeenObjects(
    (SeenType("Order", 10), SeenType("fatture", 11), SeenType("Vendor", 3)),
    (SeenSide("Order", "fatture", 10, 1, 2, 2, ("O9",), ("O1", "O2")), SeenSide("fatture", "Order", 11, 0, 0, 1, (), ())),
)


def checked(quantity, *more: Decision):
    model = build([said(1, "x", link("ordine", "fattura", quantity))],
                  [chosen(1, Fact(kind="in_data", object="ordine", name="Order")), *more])
    return compare(model, [LogObjects("log", "Log", "p", "P", SEEN)])


@pytest.mark.parametrize(("quantity", "finding", "broken", "examples"), [
    ("one", "broken", 3, ("O9", "O1", "O2")), ("at_most_one", "broken", 2, ("O1", "O2")), ("at_least_one", "broken", 1, ("O9",)),
    ("many", "holds", 0, ()), (None, "unstated", 0, ()),
])
def test_a_declaration_is_checked_object_by_object(quantity, finding, broken, examples):
    found = next(one for one in checked(quantity).sides if one.seen.object == "Order")
    assert (found.finding, found.broken, found.examples) == (finding, broken, examples)


def test_more_than_one_never_seen_is_not_a_contradiction():
    model = build([said(1, "x", link("fattura", "ordine", "many"))], [chosen(1, Fact(kind="in_data", object="ordine", name="Order"))])
    found = compare(model, [LogObjects("log", "Log", "p", "P", SEEN)])
    assert next(one for one in found.sides if one.seen.object == "fatture").finding == "never_more"


def test_only_equal_names_are_matched_alone_and_the_rest_is_shown():
    model = build([said(1, "x", link("ordine", "fattura", "one"))], [])
    found = compare(model, [LogObjects("log", "Log", "p", "P", SEEN)])
    # «Order» non e' «ordine» per il codice: lo dice il consulente. Intanto nessuna contraddizione.
    assert [(one.type, one.chosen) for one in found.matches] == [("fatture", False)]
    assert found.sides == () and [one.type for one in found.undeclared] == ["Order", "Vendor"]


def test_a_type_chosen_for_one_log_does_not_hide_the_others():
    model = build([said(1, "x", link("ordine", "fattura", "one"))], [chosen(1, Fact(kind="in_data", object="ordine", name="Order"))])
    other = SeenObjects((SeenType("Ordini", 4), SeenType("fatture", 4)), (SeenSide("Ordini", "fatture", 4, 0, 0, 1, (), ()),))
    found = compare(model, [LogObjects("uno", "", "p", "", SEEN), LogObjects("due", "", "q", "", other)])
    assert [(one.log_id, one.type, one.chosen) for one in found.matches if one.key == model.objects[1].key or one.type.startswith("Ord")] == [
        ("uno", "Order", True), ("due", "Ordini", False)]


# --------------------------------------------------------------------------- #
# Che cosa si tiene della risposta del modello
# --------------------------------------------------------------------------- #


def test_a_reading_keeps_only_what_the_sentence_says():
    sentences = [said(0, "Un ordine può avere più consegne"), said(1, "La fattura bloccata si richiama"), said(2, "Fa freddo")]
    answer = ConceptReading.model_validate({"facts": [
        {"statement": 0, "kind": "link", "object": "ordine", "name": "consegna", "quantity": "many", "detail": None},
        # Inventati: mai nominati nella frase.
        {"statement": 0, "kind": "link", "object": "ordine", "name": "nota di credito", "quantity": "many", "detail": None},
        {"statement": 0, "kind": "object", "object": "contratto", "name": None, "quantity": None, "detail": None},
        # Una frase che non c'e', e un fatto a meta'.
        {"statement": 9, "kind": "object", "object": "ordine", "name": None, "quantity": None, "detail": None},
        {"statement": -1, "kind": "object", "object": "freddo", "name": None, "quantity": None, "detail": None},
        {"statement": 0, "kind": "link", "object": "ordine", "name": None, "quantity": "one", "detail": None},
        # Lo stato c'e', quello di prima no: cade solo quello.
        {"statement": 1, "kind": "state", "object": "fattura", "name": "bloccata", "quantity": "one", "detail": "registrata"},
        {"statement": 1, "kind": "activity", "object": "fattura", "name": "Richiamare la fattura", "quantity": None, "detail": None},
        {"statement": 1, "kind": "activity", "object": "fattura", "name": "Pagare il fornitore estero", "quantity": None, "detail": None},
    ]})
    assert parse(answer, sentences) == {
        "s0": (link("ordine", "consegna", "many"),),
        "s1": (Fact(kind="state", object="fattura", name="bloccata"), Fact(kind="activity", object="fattura", name="Richiamare la fattura")),
        "s2": (),
    }


def test_a_name_in_another_alphabet_is_looked_for_as_it_is_written():
    answer = ConceptReading.model_validate({"facts": [
        {"statement": 0, "kind": "object", "object": name, "name": None, "quantity": None, "detail": None} for name in ("заказ", "счёт", "€")]})
    assert parse(answer, [said(0, "Каждый Заказ")]) == {"s0": (Fact(kind="object", object="заказ"),)}


def test_the_prompt_shows_each_sentence_with_its_number_and_its_words():
    assert render([said(0, "Uno"), said(1, "Due")]).splitlines() == [
        "[A0] Uno", "     Parole della fonte: «Uno»", "[A1] Due", "     Parole della fonte: «Due»",
    ]
