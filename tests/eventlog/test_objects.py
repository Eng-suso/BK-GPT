"""Il log a oggetti: riferimenti, punti di vista e cardinalita', contati a mano e contro ``scripts/ocel_reference.py``."""

from __future__ import annotations

import random
import contextlib
import gc
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.eventlog.mapping import ColumnMapping, MappingError, ObjectColumn, Period, apply_mapping
from backend.eventlog.objects import (
    Cardinality,
    EventObject,
    Integrity,
    Loss,
    ObjectEvent,
    ObjectLink,
    ObjectLog,
    ObjectRef,
    ObjectType,
    Relation,
    UnknownObjectType,
    cardinalities,
    object_log,
    project,
)
from backend.eventlog.readers import Table
from scripts import ocel_reference

START = datetime(2026, 1, 5, 9, tzinfo=UTC)


def ref(name: str) -> ObjectRef:
    kind, code = name.split(":")
    return ObjectRef(kind, code)


def event(row: int, activity: str, *objects: str, **values) -> ObjectEvent:
    return ObjectEvent(row, activity, START + timedelta(hours=row), tuple(EventObject(ref(name)) for name in objects), {}, **values)


def link(source: str, target: str, role: str = "", **values) -> ObjectLink:
    return ObjectLink(ref(source), ref(target), role, **values)


def orders() -> ObjectLog:
    """Due ordini con due righe ciascuno; una consegna porta righe dei due ordini, una fattura li copre entrambi.

    ordine-riga 1:N, riga-consegna N:1, ordine-fattura N:M (o1 ha due fatture, f1 copre due ordini), ordine-contratto 1:1.
    """
    names = "ordine:o1 ordine:o2 riga:r1 riga:r2 riga:r3 riga:r4 consegna:c1 fattura:f1 fattura:f2 contratto:k1 contratto:k2"
    return object_log("real", [
        event(2, "Ordine creato", "ordine:o1", "riga:r1", "riga:r2", cost=10.0),
        event(3, "Ordine creato", "ordine:o2", "riga:r3", "riga:r4", cost=20.0),
        event(4, "Riga preparata", "ordine:o1", "riga:r1"),
        event(5, "Riga preparata", "ordine:o1", "riga:r2"),
        event(6, "Consegna partita", "consegna:c1", "riga:r1", "riga:r3"),
        event(7, "Fattura emessa", "fattura:f1", "ordine:o1", "ordine:o2", cost=5.0),
        event(8, "Fattura emessa", "fattura:f2", "ordine:o1"),
    ], {ref(name): {} for name in names.split()}, [
        link("ordine:o1", "riga:r1"), link("ordine:o1", "riga:r2"), link("ordine:o2", "riga:r3"), link("ordine:o2", "riga:r4"),
        link("riga:r1", "consegna:c1"), link("riga:r3", "consegna:c1"),
        link("ordine:o1", "fattura:f1"), link("ordine:o2", "fattura:f1"), link("ordine:o1", "fattura:f2"),
        link("ordine:o1", "contratto:k1"), link("ordine:o2", "contratto:k2"),
    ])


def test_every_point_of_view_says_what_it_loses():
    log = orders()

    assert {kind: project(log, kind).loss for kind in log.types()} == {
        # o1 ha due righe preparate e due fatture; la consegna non cita ordini.
        "ordine": Loss(left_out=1, copied=1, copies=1, mixed_cases={"fattura": 1, "riga": 1}),
        # Restano fuori le due fatture; copiati i due ordini e la consegna.
        "riga": Loss(left_out=2, copied=3, copies=3),
        "consegna": Loss(left_out=6),
        "fattura": Loss(left_out=5),
        "contratto": Loss(left_out=7),
    }


def test_a_copied_event_stays_the_same_event():
    seen = project(orders(), "ordine").log

    assert [(e.case_id, e.activity) for e in seen.events if e.source_row == 7] == [("o1", "Fattura emessa"), ("o2", "Fattura emessa")]
    # Sommando le righe la fattura conta due volte; contando gli eventi, una.
    assert sum(e.cost or 0 for e in seen.events) == 40
    assert sum({e.source_row: e.cost or 0 for e in seen.events}.values()) == 35


def test_cardinalities_are_the_observed_ones():
    found = cardinalities(orders())

    assert {relation: value.observed for relation, value in found.items()} == {
        Relation("ordine", "", "riga"): "1:N",
        Relation("riga", "", "consegna"): "N:1",
        Relation("ordine", "", "fattura"): "N:M",
        Relation("ordine", "", "contratto"): "1:1",
    }
    assert found[Relation("ordine", "", "fattura")] == Cardinality(pairs=3, most_targets=2, most_sources=2)


def test_a_guessed_link_never_counts_as_written():
    objects = {ref("ordine:o1"): {}, ref("fattura:f1"): {}, ref("fattura:f2"): {}}
    log = object_log("real", [], objects, [link("ordine:o1", "fattura:f1"), link("ordine:o1", "fattura:f2", certainty="ambiguous")])

    assert len(log.links) == 2
    assert cardinalities(log) == {Relation("ordine", "", "fattura"): Cardinality(1, 1, 1)}


def test_broken_references_are_counted_not_hidden():
    log = object_log(
        "real",
        [event(2, "A", "ordine:o1", "ordine:perso"), event(3, "A", "ordine:perso"), event(4, "A", "ordine:o1", "ordine:o1")],
        {ref("ordine:o1"): {}, ref("ordine:o2"): {}},
        [link("ordine:o1", "ordine:o2"), link("ordine:o1", "ordine:o2"), link("ordine:perso", "ordine:o1")],
    )

    assert log.integrity == Integrity(
        event_links_to_nowhere=2, object_links_to_nowhere=1, repeated_event_links=1, repeated_object_links=1,
        events_without_objects=1, objects_without_events=1,
    )
    assert len(log.events) == 3
    assert project(log, "ordine").loss.left_out == 1


def test_the_same_code_in_two_types_is_two_objects():
    log = object_log("real", [event(2, "A", "ordine:7", "fornitore:7")], {ref("ordine:7"): {}, ref("fornitore:7"): {}})

    assert log.types() == {"ordine": 1, "fornitore": 1}
    assert len(project(log, "ordine").log.events) == 1


def test_an_object_with_two_roles_is_one_case():
    owner = ref("persona:p1")
    both = ObjectEvent(2, "Approva", START, (EventObject(owner, "chiede"), EventObject(owner, "approva")), {})

    seen = project(object_log("real", [both], {owner: {}}), "persona")

    assert len(seen.log.events) == 1
    assert seen.loss == Loss()


def test_an_unknown_point_of_view_is_refused():
    with pytest.raises(UnknownObjectType, match="«pagamento»"):
        project(orders(), "pagamento")


@pytest.mark.parametrize("seed", range(25))
def test_random_logs_match_the_independent_count(seed: int):
    chance = random.Random(seed)
    kinds = ["a", "b", "c"][: chance.randint(1, 3)]
    declared = [f"{chance.choice(kinds)}:{number}" for number in range(chance.randint(1, 12))]
    named = [*declared, "a:perso"]
    events = [event(row, chance.choice("XYZ"), *chance.choices(named, k=chance.randint(0, 4))) for row in range(2, 42)]
    links = [link(chance.choice(named), chance.choice(named), chance.choice(["", "r"])) for _ in range(15)]

    log = object_log("real", events, {ref(name): {} for name in declared}, links)
    # Il conteggio indipendente conosce solo codici: qui sono unici, come nello standard.
    expected = ocel_reference.count(
        [ocel_reference.Object(name, name[0], 0, 0, [
            (":".join(one.target), one.role) for one in links if ":".join(one.source) == name
        ]) for name in declared],
        [ocel_reference.Event(str(one.source_row), one.activity, [(":".join(o.object), o.role) for o in one.objects]) for one in events],
    )

    totals = expected["totals"]
    from_nowhere = sum(one.source not in log.objects for one in links)
    assert log.types() == expected["objects_per_type"]
    assert log.integrity.event_links_to_nowhere == totals.get("event_relations_to_nowhere", 0)
    assert log.integrity.object_links_to_nowhere == totals["object_relations_to_nowhere"] + from_nowhere
    assert log.integrity.events_without_objects == totals["events_without_objects"]
    assert log.integrity.objects_without_events == totals["objects_without_events"]
    for kind, lost in expected["as_one_case"].items():
        found = project(log, kind).loss
        assert (found.left_out, found.copied, found.copies, found.mixed_cases) == (
            lost["left_out"], lost["copied"], lost["copies"], lost["mixed_cases"]
        )
    assert {
        f"{one.source} -> {one.role or '(senza ruolo)'} -> {one.target}": (value.pairs, value.most_targets, value.most_sources)
        for one, value in cardinalities(log).items()
    } == {name: (value["pairs"], value["most_targets"], value["most_sources"]) for name, value in expected["cardinalities"].items()}


def test_a_file_with_one_case_column_loses_nothing():
    table = Table(("pratica", "riga", "passo", "fine", "sede"), (
        ("p1", "1", "Apri", "2026-01-05T09:00", "Roma"),
        ("p1", "2", "Apri", "2026-01-05T09:00", "Roma"),
        ("p1", "1", "Chiudi", "2026-01-06T09:00", ""),
    ))
    mapping = ColumnMapping(
        case_id=("pratica", "riga"), activity=("passo",), end="fine", case_attributes=({"column": "sede", "name": "sede"},)
    )

    log, quality = apply_mapping(table, mapping)

    assert [(e.case_id, e.source_row) for e in log.events] == [("p1 · 1", 2), ("p1 · 2", 3), ("p1 · 1", 4)]
    assert log.case_attributes == {"p1 · 1": {"sede": "Roma"}, "p1 · 2": {"sede": "Roma"}}
    assert (quality.events, quality.cases) == (3, 2)


def test_a_file_without_usable_rows_is_an_empty_log():
    log, quality = apply_mapping(Table(("caso", "passo", "fine"), (("", "Apri", "2026-01-05"),)), ColumnMapping(
        case_id=("caso",), activity=("passo",), end="fine",
    ))

    assert log.events == ()
    assert quality.events == 0


# --------------------------------------------------------------------------- #
# Dal file del consulente
# --------------------------------------------------------------------------- #

FILE = Table(("ordine", "passo", "fine", "fattura", "fornitore"), (
    ("o1", "Crea ordine", "2026-01-05T09:00", "", "f"),
    ("o1", "Registra fattura", "2026-01-06T09:00", "100", "f"),
    ("o1", "Registra fattura", "2026-01-07T09:00", "101", "f"),
    ("o2", "Crea ordine", "2026-01-05T10:00", "", "f"),
    ("o2", "Registra fattura", "2026-01-08T09:00", "100", "f"),
    ("o3", "Crea ordine", "2026-01-05T11:00", "", ""),
))
PLAIN = ColumnMapping(case_id=("ordine",), activity=("passo",), end="fine")
WITH_OBJECTS = PLAIN.model_copy(update={"objects": (
    ObjectColumn(column="fattura", name="Fattura"), ObjectColumn(column="fornitore", name="Fornitore"),
)})


def test_the_objects_of_a_file_are_counted_and_the_case_view_does_not_change():
    plain, without = apply_mapping(FILE, PLAIN)
    log, quality = apply_mapping(FILE, WITH_OBJECTS)

    assert without.objects == ()
    assert log.events == plain.events
    assert quality.objects == (
        # o1 ha due fatture: vista per ordine, la stessa attività mescola due storie.
        ObjectType("ordine", True, ("ordine",), 3, 6, Loss(mixed_cases={"Fattura": 1})),
        # La fattura 100 è di due ordini.
        ObjectType("Fattura", False, ("fattura",), 2, 3, Loss(left_out=3, mixed_cases={"ordine": 1})),
        ObjectType("Fornitore", False, ("fornitore",), 1, 5, Loss(left_out=1, mixed_cases={"Fattura": 1, "ordine": 1})),
    )


def test_excluded_cases_take_their_objects_with_them():
    _, quality = apply_mapping(FILE, WITH_OBJECTS.model_copy(update={"period": Period(until=date(2026, 1, 7))}))

    assert quality.cases == 2
    assert {one.name: (one.objects, one.events) for one in quality.objects} == {"ordine": (2, 4), "Fattura": (2, 2), "Fornitore": (1, 3)}


def test_a_start_and_its_end_are_one_event_even_if_only_one_names_the_invoice():
    table = Table(("ordine", "passo", "quando", "fase", "fattura"), (
        ("o1", "Paga", "2026-01-05T09:00", "start", ""),
        ("o1", "Paga", "2026-01-05T10:00", "complete", "100"),
        ("o1", "Paga", "2026-01-06T09:00", "start", "101"),
        ("o1", "Paga", "2026-01-06T10:00", "complete", ""),
    ))
    mapping = ColumnMapping(
        case_id=("ordine",), activity=("passo",), timestamp="quando", lifecycle="fase",
        objects=(ObjectColumn(column="fattura", name="Fattura"),),
    )

    log, quality = apply_mapping(table, mapping)

    assert [(e.start is not None, e.source_row) for e in log.events] == [(True, 3), (True, 5)]
    assert [(one.name, one.objects, one.events) for one in quality.objects] == [("ordine", 1, 2), ("Fattura", 2, 2)]


@pytest.mark.parametrize(("objects", "problem"), [
    ([{"column": "fattura", "name": "ordine"}], "stesso nome"),
    ([{"column": "fattura", "name": "X"}, {"column": "fornitore", "name": "X"}], "stesso nome"),
    ([{"column": "ordine", "name": "Pratica"}], "già un oggetto"),
    ([{"column": "fattura", "name": f"n{number}"} for number in range(21)], "20"),
])
def test_object_choices_that_make_no_sense_are_refused(objects, problem):
    with pytest.raises(ValidationError, match=problem):
        ColumnMapping.model_validate({**PLAIN.model_dump(), "objects": objects})


def test_reading_several_logs_at_once_leaves_the_garbage_collector_as_it_was():
    broken = PLAIN.model_copy(update={"case_id": ("manca",)})

    def read(number: int) -> None:
        with contextlib.suppress(MappingError):
            apply_mapping(FILE, broken if number % 3 == 0 else PLAIN)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(read, range(60)))
    assert gc.isenabled()

    gc.disable()
    try:
        apply_mapping(FILE, PLAIN)
        assert not gc.isenabled()
    finally:
        gc.enable()
