"""Abbinamenti per importo: solo la combinazione unica, e i totali entro la tolleranza."""

from __future__ import annotations

import random

import pytest

from backend.eventlog.amounts import Tolerance, match_amounts
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.documents import DocumentKind, document_cases, match_documents
from backend.eventlog.mapping import ColumnMapping, NumberFormat, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table

EXACT = Tolerance()


@pytest.mark.parametrize(("firsts", "seconds", "certain", "by_order", "ambiguous"), [
    ([10], [10], [((0,), (0,))], [], []),
    ([10, 20], [30], [((0, 1), (0,))], [], []),
    ([30], [10, 20], [((0,), (0, 1))], [], []),
    ([10, 25, 7], [17, 25], [((0, 2), (0,)), ((1,), (1,))], [], []),
    # Due uguali e due uguali: conta solo l'ordine.
    ([5, 5], [5, 5], [], [((0,), (0,)), ((1,), (1,))], []),
    # 10+20 oppure 30: non si sceglie.
    ([10, 20, 30], [30, 30], [], [], [((0, 1, 2), (0, 1))]),
    # Non torna tutto: resta fuori solo cio' che non torna.
    ([10, 99], [10, 40], [((0,), (0,))], [], []),
    ([10], [11], [], [], []),
    # Una nota di credito cambia i conti: non si abbina.
    ([10, -10], [10], [], [], []),
])
def test_only_the_one_possible_combination(firsts, seconds, certain, by_order, ambiguous) -> None:
    found = match_amounts(firsts, seconds, EXACT)
    assert (list(found.certain), list(found.by_order), list(found.ambiguous)) == (certain, by_order, ambiguous)


def test_tolerance_is_the_wider_of_the_two() -> None:
    assert not match_amounts([100], [102], EXACT).certain
    assert match_amounts([100], [102], Tolerance(share=0.02)).certain
    assert match_amounts([100], [102], Tolerance(share=0.001, absolute=2)).certain


def _groups(dice: random.Random, value, most: int):
    """Uno a molti e molti a uno nella stessa lista, mescolati, con gli abbinamenti veri."""
    firsts, seconds, pairs = [], [], []
    for _ in range(dice.randint(1, most)):
        parts = [value() for _ in range(dice.randint(1, 3))]
        many, one = (firsts, seconds) if dice.random() < 0.5 else (seconds, firsts)
        whole = (one is seconds, len(one))
        for part in parts:
            pairs.append(((many is seconds, len(many)), whole))
            many.append(part)
        one.append(round(sum(parts), 2))
    return firsts, seconds, {tuple(position for _, position in sorted(pair)) for pair in pairs}


def _divisions(firsts, seconds):
    """Forza bruta: ogni modo di raggruppare tutti i documenti, tenendo quelli in cui ogni gruppo ha un intero solo e torna."""
    documents = [*((0, i) for i in range(len(firsts))), *((1, i) for i in range(len(seconds)))]

    def split(left):
        if not left:
            yield []
            return
        for rest in split(left[1:]):
            yield [[left[0]], *rest]
            for at, block in enumerate(rest):
                yield [*rest[:at], [left[0], *block], *rest[at + 1:]]

    for blocks in split(documents):
        sides = [(tuple(sorted(i for side, i in block if side == 0)), tuple(sorted(i for side, i in block if side == 1))) for block in blocks]
        if all(ones and others and min(len(ones), len(others)) == 1 and sum(firsts[i] for i in ones) == sum(seconds[i] for i in others) for ones, others in sides):
            yield set(sides)


@pytest.mark.parametrize("seed", range(40))
def test_certain_means_in_every_possible_division(seed: int) -> None:
    """Contro la forza bruta: cio' che e' certo sta in tutte le ripartizioni che tornano, anche in quelle che mescolano i due versi."""
    dice = random.Random(seed)
    firsts, seconds, _ = _groups(dice, lambda: dice.randint(1, 9), 2)
    every = list(_divisions(firsts, seconds))
    found = match_amounts(firsts, seconds, EXACT)
    assert set(found.certain) == set.intersection(*every)


@pytest.mark.parametrize(("value", "recall"), [
    (lambda dice: round(dice.uniform(10, 5000), 2), 0.99),
    # Importi tondi: tornano in piu' modi, e allora si dice ambiguo.
    (lambda dice: dice.randint(1, 20) * 100, 0.6),
])
def test_many_to_many_pairs_are_never_wrong_when_certain(value, recall) -> None:
    dice = random.Random(7)
    right = wrong = every = offered = 0
    for _ in range(1500):
        firsts, seconds, truth = _groups(dice, lambda: value(dice), 3)
        found = match_amounts(firsts, seconds, EXACT)
        certain = {(one, other) for ones, others in found.certain for one in ones for other in others}
        possible = {(one, other) for ones, others in (*found.ambiguous, *found.by_order) for one in ones for other in others}
        right, wrong, every = right + len(certain & truth), wrong + len(certain - truth), every + len(truth)
        offered += len((certain | possible) & truth)
    assert wrong == 0
    assert right / every >= recall and offered / every >= 0.99


MAPPING = ColumnMapping(
    case_id=("viaggio",), activity=("evento",), end="quando", timestamps=TimestampFormat(timezone="UTC"), numbers=NumberFormat(decimal=",", thousands="."),
)
KINDS = (DocumentKind("Carica collo"), DocumentKind("Consegna bolla"))


def _trips(trips: dict[str, list[tuple[str, int, str]]]):
    """Un trasporto: colli in chili, bolle che ne coprono piu' d'uno. «portata» e' del viaggio, non del collo."""
    rows = tuple((trip, step, f"2026-01-{day:02d}T08:00:00", weight, "1.500,00" if trip < "m" else "900,00") for trip, steps in trips.items() for step, day, weight in steps)
    table = Table(header=("viaggio", "evento", "quando", "chili", "portata"), rows=rows)
    return apply_mapping(table, MAPPING)[0], table, MAPPING


TRIPS = {
    "a": [("Carica collo", 1, "10,5"), ("Carica collo", 2, "20"), ("Consegna bolla", 3, "30,5")],
    "b": [("Carica collo", 1, "10"), ("Consegna bolla", 3, "12")],
    "c": [("Carica collo", 1, "10"), ("Carica collo", 1, "7"), ("Consegna bolla", 3, "10")],
    "x": [("Carica collo", 1, "10"), ("Consegna bolla", 2, "15"), ("Carica collo", 4, "5")],
    "y": [("Carica collo", 1, "10"), ("Consegna bolla", 2, "")],
    "z": [("Carica collo", 1, "10")],
}


def test_totals_and_one_to_many_on_shipments() -> None:
    log = _trips(TRIPS)
    plain = match_documents(*log, kinds=KINDS)
    assert plain.amounts == ("chili",) and plain.flat_amounts == ("portata",)
    assert plain.pairs[0].balance is None

    pair = match_documents(*log, kinds=KINDS, amount="chili").pairs[0]
    outcomes = {item.outcome: (item.cases, item.firsts, item.seconds) for item in pair.outcomes}
    assert outcomes["amount"] == (3, 5, 3)
    assert sum(item.firsts for item in pair.outcomes) == pair.firsts and sum(item.seconds for item in pair.outcomes) == pair.seconds
    balance = pair.balance
    assert balance is not None
    assert (balance.cases, balance.balanced, balance.over, balance.under, balance.ahead, balance.unknown) == (5, 1, 1, 1, 1, 1)

    loose = match_documents(*log, kinds=KINDS, amount="chili", tolerance=Tolerance(share=0.2)).pairs[0].balance
    assert loose is not None and loose.over == 0 and loose.balanced == 2


def test_the_cases_behind_a_difference_show_their_rows() -> None:
    log = _trips(TRIPS)
    for finding, case, rows in (("over", "b", (5, 6)), ("under", "c", (7, 8, 9)), ("ahead", "x", (10, 11, 12))):
        total, page = document_cases(*log, kinds=KINDS, reference=None, pair=0, finding=finding, offset=0, limit=10, amount="chili")
        assert total == 1 and (page[0].case_id, page[0].rows) == (case, rows)


def test_the_consultant_may_choose_a_column_that_looks_like_the_case_but_not_one_without_numbers() -> None:
    log = _trips(TRIPS)
    assert match_documents(*log, kinds=KINDS, amount="portata").pairs[0].balance is not None
    with pytest.raises(UnknownChoice):
        match_documents(*log, kinds=KINDS, amount="evento")


def test_an_amount_is_never_offered_as_the_document_number() -> None:
    trips = {f"t{i}": [("Carica collo", 1, f"{i + 1},5"), ("Carica collo", 1, f"{i + 1},7"), ("Consegna bolla", 2, f"{i + 1},5"), ("Consegna bolla", 2, f"{i + 1},7")] for i in range(5)}
    assert match_documents(*_trips(trips), kinds=KINDS).references == ()
    whole = {trip: [(step, day, weight.replace(",", "")) for step, day, weight in steps] for trip, steps in trips.items()}
    assert match_documents(*_trips(whole), kinds=KINDS).references == ("chili",)


def test_a_document_recorded_several_times_counts_once_only_when_asked() -> None:
    header = ("viaggio", "evento", "quando", "ddt", "chili")
    rows = []
    for trip in range(6):
        rows += [
            (f"t{trip}", "Carica collo", f"2026-05-0{day}T08:00:00", f"D{trip}{number}", chili)
            # Lo stesso documento scritto due volte, con l'intero peso.
            for day, number, chili in ((1, 1, "10"), (2, 1, "10"), (3, 2, "7"))
        ]
        rows += [(f"t{trip}", "Consegna bolla", f"2026-05-0{day}T18:00:00", f"D{trip}{number}", chili) for day, number, chili in ((4, 1, "10"), (5, 2, "7"))]
    table = Table(header=header, rows=tuple(rows))
    mapping = ColumnMapping(case_id=("viaggio",), activity=("evento",), end="quando")
    log = apply_mapping(table, mapping)[0]
    plain = match_documents(log, table, mapping, kinds=KINDS, reference="ddt", amount="chili")
    once = match_documents(log, table, mapping, kinds=KINDS, reference="ddt", amount="chili", once=True)
    assert plain.copies == once.copies == 6
    assert "ddt" not in (*plain.amounts, *plain.flat_amounts)
    assert plain.pairs[0].balance.under == 6 and once.pairs[0].balance.balanced == 6


def test_the_number_of_the_only_document_of_a_case_is_recognised() -> None:
    """Il DDT e' lo stesso su tutto il viaggio, ma non sta sulla prenotazione: non e' il numero del viaggio."""
    header = ("viaggio", "evento", "quando", "ddt", "pratica", "vettore")
    rows = []
    for trip in range(12):
        steps = (("Prenota", 1), ("Carica collo", 2), ("Carica collo", 3), ("Consegna bolla", 4), ("Consegna bolla", 5))
        rows += [
            (f"t{trip}", step, f"2026-05-0{day}T08:00:00", "" if step == "Prenota" else f"D{trip}", f"PR{trip}", "" if step == "Prenota" else f"V{trip % 3}")
            for step, day in steps
        ]
    table = Table(header=header, rows=tuple(rows))
    mapping = ColumnMapping(case_id=("viaggio",), activity=("evento",), end="quando")
    assert match_documents(apply_mapping(table, mapping)[0], table, mapping, kinds=KINDS).references == ("ddt",)
