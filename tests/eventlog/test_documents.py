"""Consegne, fatture e pagamenti: associati con la prova giusta, o non associati con il motivo."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.documents import DocumentKind, PairReport, document_cases, match_documents, suggest_kinds
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table

MAPPING = ColumnMapping(case_id=("caso",), activity=("passo",), end="fine", timestamps=TimestampFormat(timezone="UTC"))
KINDS = (DocumentKind("Consegna", "Annulla consegna"), DocumentKind("Fattura", "Annulla fattura"), DocumentKind("Paga"))
DAY = 86_400
Step = tuple[str, float] | tuple[str, float, str]


def _log(cases: dict[str, list[Step]], *, regular: int = 30):
    """I casi della prova fra casi regolari: fattura dopo 3 giorni, pagamento dopo altri 10. Il file dura 200 giorni."""
    usual = {
        f"r{i}": [("Consegna", 5 * i, f"C{i}"), ("Fattura", 5 * i + 3, f"C{i}"), ("Paga", 5 * i + 13, f"C{i}")]
        for i in range(regular)
    }
    usual["fine"] = [("Ordine", 200)] * 2
    rows = tuple(
        (case, step[0], (datetime(2026, 1, 1) + timedelta(days=step[1])).isoformat(), step[2] if len(step) > 2 else "", case)
        for case, steps in ({**usual, **cases}).items() for step in steps
    )
    table = Table(header=("caso", "passo", "fine", "numero", "ordine"), rows=rows)
    log, _ = apply_mapping(table, MAPPING)
    return log, table


def test_a_number_written_in_two_ways_is_the_same_document() -> None:
    cases = {f"p{i}": [("Consegna", 1, f"00{i}7a"), ("Consegna", 2, f"{i}8"), ("Fattura", 3, f" {i}8"), ("Fattura", 4, f"{i}7A")] for i in range(1, 40)}
    log, table = _log(cases)
    report = match_documents(log, table, MAPPING, kinds=(DocumentKind("Consegna"), DocumentKind("Fattura")), reference="numero")
    assert _found(report.pairs[0])["reference"][1:] == (78 + 30, 78 + 30)


def _found(pair: PairReport) -> dict[str, tuple[int, int, int]]:
    return {item.outcome: (item.cases, item.firsts, item.seconds) for item in pair.outcomes}


@pytest.mark.parametrize(("steps", "outcome", "counts"), [
    ([("Consegna", 1), ("Fattura", 2)], "only", (31, 31, 31)),
    ([("Consegna", 1), ("Fattura", 2), ("Consegna", 3), ("Fattura", 4)], "order", (1, 2, 2)),
    ([("Consegna", 1), ("Consegna", 2), ("Fattura", 4)], "more_first", (1, 2, 1)),
    ([("Consegna", 1), ("Fattura", 4), ("Fattura", 5)], "more_second", (1, 1, 2)),
    ([("Consegna", 1)], "no_second", (1, 1, 0)),
    ([("Consegna", 199)], "recent", (1, 1, 0)),
    ([("Fattura", 1)], "no_first", (1, 0, 1)),
    ([("Consegna", 1), ("Fattura", 2), ("Annulla fattura", 3)], "second_cancelled", (1, 1, 0)),
    ([("Consegna", 1), ("Annulla consegna", 2), ("Fattura", 3)], "first_cancelled", (1, 0, 1)),
    ([("Consegna", 1), ("Consegna", 2), ("Fattura", 3), ("Fattura", 4), ("Annulla consegna", 9)], "first_cancelled", (1, 1, 2)),
    ([("Consegna", 1), ("Consegna", 2), ("Fattura", 3), ("Fattura", 4), ("Annulla fattura", 9)], "second_cancelled", (1, 2, 1)),
    # Un annullamento solo non spiega due fatture di troppo.
    ([("Consegna", 1), ("Consegna", 2), ("Annulla consegna", 3), *[("Fattura", day) for day in (4, 5, 6)]], "more_second", (1, 1, 3)),
])
def test_every_document_gets_an_outcome(steps: list[Step], outcome: str, counts: tuple[int, int, int]) -> None:
    # Il passo che manca in quella prova deve comunque stare nel log, o non si puo' scegliere.
    filler: dict[str, list[Step]] = {"x": [("Annulla consegna", 0), ("Annulla fattura", 0)]}
    log, table = _log({"prova": steps, **filler})
    pair = match_documents(log, table, MAPPING, kinds=KINDS).pairs[0]

    assert _found(pair)[outcome] == counts
    assert sum(item.firsts for item in pair.outcomes) == pair.firsts
    assert sum(item.seconds for item in pair.outcomes) == pair.seconds


def test_a_cancellation_removes_the_last_valid_document() -> None:
    log, table = _log({
        "rifatta": [("Consegna", 1), ("Fattura", 2), ("Annulla fattura", 3), ("Fattura", 4)],
        "a_vuoto": [("Annulla consegna", 1), ("Consegna", 2), ("Fattura", 3)],
    })
    report = match_documents(log, table, MAPPING, kinds=KINDS)

    invoices = report.kinds[1]
    assert (invoices.recorded, invoices.cancelled, invoices.stray_cancellations) == (33, 1, 0)
    assert report.kinds[0].stray_cancellations == 1
    assert _found(report.pairs[0])["only"] == (32, 32, 32)


def test_the_cancellation_that_explains_the_difference_is_in_the_proof() -> None:
    log, table = _log({"due": [("Consegna", 1), ("Consegna", 2), ("Fattura", 3), ("Fattura", 4), ("Annulla consegna", 9)], "x": [("Annulla fattura", 0)]})
    _, page = document_cases(log, table, MAPPING, kinds=KINDS, reference=None, pair=0, finding="first_cancelled", offset=0, limit=5)
    assert [table.rows[row - 2][1] for row in page[0].rows] == ["Consegna", "Consegna", "Fattura", "Fattura", "Annulla consegna"]


def test_a_cancelled_document_with_another_number_explains_nothing() -> None:
    cases: dict[str, list[Step]] = {
        f"m{i}": [("Consegna", i, f"A{i}"), ("Consegna", i, f"B{i}"), ("Fattura", i + 1, f"A{i}"), ("Fattura", i + 2, f"C{i}"), ("Annulla fattura", i + 3, f"C{i}")]
        for i in range(5)
    }
    log, table = _log(cases)
    kinds = (DocumentKind("Consegna"), DocumentKind("Fattura", "Annulla fattura"))
    pair = match_documents(log, table, MAPPING, kinds=kinds, reference="numero").pairs[0]
    assert _found(pair) == {"reference": (35, 35, 35), "no_second": (5, 5, 0)}


def test_the_number_of_the_document_settles_what_the_order_cannot() -> None:
    cases: dict[str, list[Step]] = {
        f"m{i}": [
            # Due consegne e una fattura sola: senza numero non si sa di quale.
            ("Consegna", i, f"A{i}"), ("Consegna", i + 1, f"B{i}"), ("Fattura", i + 5, f"B{i}"),
            # Una fattura pagata due volte.
            ("Paga", i + 9, f"B{i}"), ("Paga", i + 20, f"B{i}"),
        ]
        for i in range(10)
    }
    cases["x"] = [("Annulla consegna", 0), ("Annulla fattura", 0)]
    log, table = _log(cases)
    blind = match_documents(log, table, MAPPING, kinds=KINDS)
    assert blind.references == ("numero",)
    assert _found(blind.pairs[0])["more_first"] == (10, 20, 10)

    seen = match_documents(log, table, MAPPING, kinds=KINDS, reference="numero")
    assert _found(seen.pairs[0]) == {"reference": (40, 40, 40), "no_second": (10, 10, 0)}
    assert seen.pairs[1].repeated_cases == 10

    total, page = document_cases(log, table, MAPPING, kinds=KINDS, reference="numero", pair=1, finding="repeated", offset=0, limit=3)
    assert total == 10 and len(page) == 3
    assert [table.rows[row - 2][1] for row in page[0].rows] == ["Fattura", "Paga", "Paga"]


def test_different_numbers_are_never_joined() -> None:
    cases: dict[str, list[Step]] = {
        f"m{i}": [("Consegna", i, f"A{i}"), ("Consegna", i, f"B{i}"), ("Fattura", i + 1, f"A{i}"), ("Fattura", i + 2, f"Z{i}")]
        for i in range(5)
    }
    log, table = _log(cases)
    pair = match_documents(log, table, MAPPING, kinds=(DocumentKind("Consegna"), DocumentKind("Fattura")), reference="numero").pairs[0]
    assert _found(pair)["other_reference"] == (5, 5, 5)


def test_the_number_of_the_order_is_not_the_number_of_a_document() -> None:
    log, table = _log({"due": [("Consegna", 1, "K"), ("Consegna", 2, "K"), ("Fattura", 3, "K")]})
    kinds = (DocumentKind("Consegna"), DocumentKind("Fattura"))
    # «numero» manca sull'ordine e non torna in altri casi: e' del documento anche se nel caso ce n'e' uno solo.
    assert match_documents(log, table, MAPPING, kinds=kinds).references == ("numero",)
    with pytest.raises(UnknownChoice, match="ordine"):
        match_documents(log, table, MAPPING, kinds=kinds, reference="ordine")


def test_the_second_recorded_first_is_said_and_does_not_shorten_the_wait() -> None:
    log, table = _log({"prima": [("Fattura", 1), ("Consegna", 9)]})
    kinds = (DocumentKind("Consegna"), DocumentKind("Fattura"))
    pair = match_documents(log, table, MAPPING, kinds=kinds).pairs[0]
    assert (pair.early, pair.early_cases) == (1, 1)
    assert pair.wait is not None and pair.wait.cases == 30 and pair.wait.typical == pair.wait.average == 3 * DAY

    total, page = document_cases(log, table, MAPPING, kinds=kinds, reference=None, pair=0, finding="early", offset=0, limit=5)
    assert total == 1 and page[0].case_id == "prima" and len(page[0].rows) == 2


def test_a_few_dates_in_the_future_do_not_make_everything_late() -> None:
    log, table = _log({"oggi": [("Consegna", 199)], "sbagliata": [("Ordine", 900)]}, regular=700)
    kinds = (DocumentKind("Consegna"), DocumentKind("Fattura"))
    # 700 casi regolari durano piu' di 199 giorni: qui conta solo che la data del 2028 non diventi la fine del file.
    late = match_documents(log, table, MAPPING, kinds=kinds).pairs[0]
    assert _found(late)["no_second"] == (1, 1, 0)


@pytest.mark.parametrize(("steps", "expected"), [
    (["Registra consegna", "Registra fattura", "Paga fattura", "Annulla fattura registrata", "Sblocca pagamento", "Modifica indicatore di consegna"],
     [("Registra consegna", None), ("Registra fattura", "Annulla fattura registrata"), ("Paga fattura", None)]),
    (["Record Goods Receipt", "Cancel Goods Receipt", "Record Invoice Receipt", "Remove Payment Block", "Clear Invoice", "Vendor creates debit memo"],
     [("Record Goods Receipt", "Cancel Goods Receipt"), ("Record Invoice Receipt", None), ("Clear Invoice", None)]),
    (["Apri ticket", "Chiudi ticket", "Propaga avviso"], []),
    (["Emetti fattura", "Apri ticket"], []),
])
def test_documents_are_recognised_by_name(steps: list[str], expected: list[tuple[str, str | None]]) -> None:
    log, _ = _log({"a": [(step, day) for day, step in enumerate(steps)]}, regular=0)
    assert [(kind.step, kind.cancelled_by) for kind in suggest_kinds(log)] == expected


@pytest.mark.parametrize("kinds", [
    (DocumentKind("Consegna"),),
    (DocumentKind("Consegna"), DocumentKind("Consegna")),
    (DocumentKind("Consegna"), DocumentKind("Fattura", "Consegna")),
    (DocumentKind("Consegna"), DocumentKind("Bolla")),
])
def test_choices_that_make_no_sense_are_refused(kinds: tuple[DocumentKind, ...]) -> None:
    log, table = _log({})
    with pytest.raises(UnknownChoice):
        match_documents(log, table, MAPPING, kinds=kinds)
