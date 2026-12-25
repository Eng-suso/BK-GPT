"""Un caso con piu' documenti: ogni documento e' una strada, e ogni passo si conta una volta sola."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from time import perf_counter

import pytest
from pydantic import ValidationError

from backend.eventlog.alignment import corrections_by_case
from backend.eventlog.conformance import check_conformance
from backend.eventlog.drawing import draw
from backend.eventlog.kpi import summarize
from backend.eventlog.mapping import ColumnMapping, MappingError, apply_mapping
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.readers import Table
from backend.eventlog.split import split_groups

BEGIN = datetime(2026, 1, 1, tzinfo=UTC)
MAPPING = ColumnMapping.model_validate({
    "case_id": ["Ordine"], "activity": ["Passo"], "timestamp": "Quando", "lifecycle": "Stato", "objects": [{"column": "Fattura", "name": "Fattura"}], "separate": "Fattura",
})


def _log(orders: dict[str, str], *, documents: bool = True) -> EventLog:
    """``R1 R2 A1``: registra la 1, registra la 2, approva la 1. Senza numero il passo e' dell'ordine."""
    names = {"O": "Ordina", "R": "Registra", "A": "Approva", "C": "Chiudi"}
    return EventLog(origin="real", events=tuple(
        CanonicalEvent(order, names[step[0]], BEGIN + timedelta(hours=at), documents=(step[1:],) if documents and step[1:] else ())
        for order, steps in orders.items() for at, step in enumerate(steps.split())
    ))


#: Due fatture mescolate in ogni ordine, sempre registrate prima di essere approvate.
REGULAR = {f"O{n}": steps for n, steps in enumerate(["O R1 R2 A1 A2 C", "O R1 A1 R2 A2 C", "O R1 R2 A2 A1 C", "O R1 A1 C"] * 10)}


def _drawn(log: EventLog):
    table = Table(header=("Ordine", "Passo", "Quando"), rows=(), format="csv")
    group = split_groups(log, table, MAPPING, column=None, detail="detailed").groups[0]
    return group, draw(group.sketch.block, name="Ordini")


def test_each_document_is_a_path_with_the_steps_of_the_whole_case():
    log = _log({"uno": "O R1 R2 A2 A1 C", "due": "O C"})
    whole = ("Ordina", "Registra", "Approva", "Chiudi")
    assert log.paths() == {"uno": [whole, whole], "due": [("Ordina", "Chiudi")]}


def test_an_invoice_approved_before_being_registered_is_found_only_with_its_document():
    tried = {"giusto": "O R1 R2 A1 A2 C", "sbagliato": "O R1 A2 R2 A1 C"}
    for documents, wrong in ((True, {"sbagliato"}), (False, set())):
        _, drawing = _drawn(_log(REGULAR, documents=documents))
        log = _log(tried, documents=documents)
        found = corrections_by_case(log, drawing.xml, drawing.elements)
        assert found.exact and {case.case_id for case in found.cases if case.corrections} == wrong
        result = check_conformance(log, drawing.xml, drawing.elements)
        assert (result.cases, result.fitting_cases) == (2, 2 - len(wrong))
        assert all(deviation.cases_affected == 1 for deviation in result.deviations)


def test_steps_and_cases_are_counted_once():
    log = _log(REGULAR)
    group, _ = _drawn(log)
    assert (group.cases, group.events) == (40, len(log.events))
    assert summarize(log) == summarize(_log(REGULAR, documents=False))
    result = check_conformance(log, _drawn(log)[1].xml, {**_drawn(log)[1].elements, "Ordina": None})
    assert result.unmodeled_activities == {"Ordina": 40}


def test_start_and_end_of_a_step_belong_to_the_same_document():
    rows = [("1", "Registra", "10:00", "start", "F1"), ("1", "Registra", "10:05", "start", "F2"),
            ("1", "Registra", "10:10", "complete", "F2"), ("1", "Registra", "11:00", "complete", "F1")]
    table = Table(
        header=("Ordine", "Passo", "Quando", "Stato", "Fattura"),
        rows=tuple((order, step, f"2026-01-01T{at}", state, bill) for order, step, at, state, bill in rows), format="csv",
    )
    log, _ = apply_mapping(table, MAPPING)
    assert {event.documents: event.end - event.start for event in log.events if event.start} == {
        ("F1",): timedelta(hours=1), ("F2",): timedelta(minutes=5),
    }


def test_two_invoices_registered_together_are_not_copies():
    table = Table(
        header=("Ordine", "Passo", "Quando", "Stato", "Fattura"),
        rows=tuple(("1", "Registra", "2026-01-01T10:00", "complete", bill) for bill in ("F1", "F2")), format="csv",
    )
    log, quality = apply_mapping(table, MAPPING.model_copy(update={"merge_repeated": True}))
    assert len(log.events) == 2 and not quality.issues


def test_paths_are_separated_only_by_a_linked_object():
    mapping = {"case_id": ["Ordine"], "activity": ["Passo"], "end": "Quando"}
    with pytest.raises(ValidationError, match="diverso dal caso"):
        ColumnMapping.model_validate({**mapping, "separate": "Ordine"})
    table = Table(header=("Ordine", "Passo", "Quando"), rows=(("1", "Registra", "2026-01-01T10:00"),), format="csv")
    with pytest.raises(MappingError, match="Fattura"):
        apply_mapping(table, ColumnMapping.model_validate({**mapping, "separate": "Fattura"}))


def test_a_start_without_its_invoice_goes_with_the_completion_that_says_it():
    rows = [("Registra", "10:00", "start", ""), ("Registra", "10:05", "start", "F2"),
            ("Registra", "10:10", "complete", "F2"), ("Registra", "11:00", "complete", "F1")]
    table = Table(
        header=("Ordine", "Passo", "Quando", "Stato", "Fattura"),
        rows=tuple(("1", step, f"2026-01-01T{at}", state, bill) for step, at, state, bill in rows), format="csv",
    )
    log, quality = apply_mapping(table, MAPPING)
    assert not quality.issues
    assert {event.documents: event.end - event.start for event in log.events if event.start} == {
        ("F1",): timedelta(hours=1), ("F2",): timedelta(minutes=5),
    }


def test_the_paths_of_a_case_with_thousands_of_invoices_are_read_at_once():
    many = 20_000
    log = EventLog(origin="real", events=tuple(
        CanonicalEvent("fornitore", step, BEGIN + timedelta(seconds=at), documents=(f"F{n}",))
        for at, (step, n) in enumerate((step, n) for step in ("Registra", "Approva") for n in range(many))
    ))
    began = perf_counter()
    assert log.paths() == {"fornitore": [("Registra", "Approva")] * many}
    assert perf_counter() - began < 5
