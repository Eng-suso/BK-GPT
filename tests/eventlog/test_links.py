"""Due log collegati da un codice comune: quale codice, in che verso, quali casi."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.links import LogCodes, find_link, link_cases, read_codes
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table

START = datetime(2026, 1, 1)
MAPPING = ColumnMapping(
    case_id=("caso",), activity=("passo",), start="inizio", end="fine", timestamps=TimestampFormat(timezone="UTC")
)
DAY = 86400


def _log(cases: list[tuple[str, float, float, str]], *, column: str = "ordine", wanted: tuple[str, ...] = (), extra=None) -> LogCodes:
    """Un caso per riga: nome, giorno di inizio, giorno di fine, codice."""
    more = extra or {}
    header = ("caso", "passo", "inizio", "fine", column, *more)
    rows = tuple(
        (case, "lavora", (START + timedelta(days=a)).isoformat(), (START + timedelta(days=b)).isoformat(), code,
         *(values(index) for values in more.values()))
        for index, (case, a, b, code) in enumerate(cases)
    )
    table = Table(header, rows)
    log, _ = apply_mapping(table, MAPPING)
    return read_codes(log, table, MAPPING, wanted=wanted)


def _orders(n: int = 20) -> list[tuple[str, float, float, str]]:
    return [(f"ACQ-{i:04d}", i, i + 2, f"PO{4500 + i}") for i in range(n)]


def _deliveries(n: int = 20, *, after: float = 5) -> list[tuple[str, float, float, str]]:
    return [(f"MAG-{i:04d}", i + after, i + after + 1, f"PO{4500 + i}") for i in range(n)]


def test_the_code_is_found_by_its_values_and_the_wait_is_measured():
    link, swapped = find_link(_log(_orders()), _log(_deliveries(), column="rif."))
    assert (link.first_column, link.second_column, swapped) == ("ordine", "rif.", False)
    assert (link.order, link.codes, link.after, link.during, link.before) == ("clear", 20, 20, 0, 0)
    assert link.wait is not None and link.wait.typical == 3 * DAY


def test_the_log_that_comes_first_is_recognised_whatever_the_order_of_the_question():
    link, swapped = find_link(_log(_deliveries(), column="rif."), _log(_orders()))
    assert swapped and link.first_column == "ordine" and link.after == 20


def test_the_same_code_written_in_two_ways_is_the_same_code():
    one = _log([(f"a{i}", i, i + 1, f"000{45000 + i}") for i in range(5)])
    other = _log([(f"b{i}", i + 2, i + 3, f" {45000 + i} ") for i in range(5)])
    found = find_link(one, other)
    assert found is not None and found[0].codes == 5


@pytest.mark.parametrize("value", [
    lambda i: str(i + 1),  # quantita' e progressivi
    lambda i: f"2026-01-{i + 1:02d}",
    lambda i: f"{i * 100},50",
    lambda i: "Milano",
    lambda i: "REP3",  # un reparto: tutti i casi hanno lo stesso
])
def test_values_that_are_equal_by_chance_are_not_a_common_code(value):
    one = _log([(f"ACQ-{i:04d}", i, i + 1, value(i)) for i in range(20)])
    other = _log([(f"MAG-{i:04d}", i + 2, i + 3, value(i)) for i in range(20)])
    assert find_link(one, other) is None


def test_the_order_wins_over_the_supplier_because_it_says_which_goes_with_which():
    supplier = {"fornitore": lambda i: f"FOR{100 + i % 4}"}
    link, _ = find_link(_log(_orders(18), extra=supplier), _log(_deliveries(20), extra=supplier))
    assert link.first_column == "ordine"


def test_who_starts_early_or_during_has_its_own_outcome():
    deliveries = _deliveries(20)
    deliveries[3] = ("MAG-ANTICIPO", 1, 9, "PO4503")  # l'ordine parte il giorno 3
    deliveries[7] = ("MAG-DURANTE", 8, 9, "PO4507")  # l'ordine va dal giorno 7 al 9
    one, other = _log(_orders()), _log(deliveries)
    link, _ = find_link(one, other)
    assert (link.after, link.during, link.before) == (18, 1, 1)
    _, [early] = link_cases(one, other, columns=None, finding="before", offset=0, limit=10)
    assert (early.code, early.first_case, early.second_case) == ("po4503", "ACQ-0003", "MAG-ANTICIPO")


def test_a_case_that_does_not_arrive_is_reported_only_if_the_other_file_covers_it():
    orders = _orders(20)
    deliveries = [row for row in _deliveries(20) if row[3] not in ("PO4505", "PO4519")]
    orders.append(("ACQ-SENZA", 5, 6, ""))
    one, other = _log(orders), _log(deliveries)
    link, _ = find_link(one, other)
    # PO4519 finisce il giorno 21 e l'attesa e' di tre: il magazzino si ferma al 23.
    assert (link.sent.cases, link.sent.linked, link.sent.missing, link.sent.outside, link.sent.uncoded) == (21, 18, 1, 1, 1)
    total, [lost] = link_cases(one, other, columns=None, finding="not_arrived", offset=0, limit=10)
    assert total == 1 and lost.first_case == "ACQ-0005" and lost.second_case is None


def test_a_case_without_origin_is_reported_only_if_the_other_file_covers_it():
    deliveries = [*_deliveries(20), ("MAG-IGNOTA", 12, 13, "PO9999"), ("MAG-VECCHIA", 1, 2, "PO1111")]
    one, other = _log(_orders()), _log(deliveries)
    link, _ = find_link(one, other)
    assert (link.received.linked, link.received.missing, link.received.outside) == (20, 1, 1)
    _, [unknown] = link_cases(one, other, columns=None, finding="no_origin", offset=0, limit=10)
    assert unknown.second_case == "MAG-IGNOTA" and unknown.first_case is None


def test_one_invoice_for_many_orders_waits_for_the_last():
    orders = _orders(6)
    # Una fattura ogni due ordini, registrata un giorno dopo la fine del secondo.
    invoices = [(f"FT-{n}00{n}", 2 * n + 4, 2 * n + 5, code) for n in range(3) for code in (f"PO{4500 + 2 * n}", f"PO{4501 + 2 * n}")]
    link, _ = find_link(_log(orders), _log(invoices))
    assert link.received.linked == 3 and link.after == 3
    assert link.wait is not None and link.wait.typical == DAY


def test_processes_that_start_in_any_order_have_no_direction():
    deliveries = [(name, a - (10 if i % 2 else 0), b, code) for i, (name, a, b, code) in enumerate(_deliveries())]
    link, _ = find_link(_log(_orders()), _log(deliveries))
    assert link.order == "mixed"


def test_the_consultant_chooses_the_columns_even_when_nothing_matches():
    one = _log([(f"a{i}", i, i + 1, str(i + 1)) for i in range(5)], wanted=("ordine",))
    other = _log([(f"b{i}", i + 2, i + 3, str(i + 1)) for i in range(5)], wanted=("ordine",))
    assert find_link(one, other) is None
    link, _ = find_link(one, other, columns=("ordine", "ordine"))
    assert link.codes == 5
    empty = _log([("z", 1, 2, "77")], wanted=("ordine",))
    link, _ = find_link(one, empty, columns=("ordine", "ordine"))
    assert (link.order, link.codes, link.wait) == ("none", 0, None)


def test_a_column_that_is_not_there_is_explained():
    with pytest.raises(UnknownChoice, match="fattura"):
        _log(_orders(), wanted=("fattura",))


def test_a_log_without_events_has_no_links():
    empty = LogCodes((), (), (), {})
    assert find_link(empty, _log(_orders())) is None
