"""Test segreti: casi che nessuno ha visto, nuovi a ogni giro.

Le altre prove usano esempi scritti da chi ha scritto il codice, e il dataset pubblico
lo conosciamo a memoria. Qui i dati nascono da un numero a caso e la risposta giusta
la da' un calcolo separato, scritto in questo file (o in `scripts/documents_reference.py`)
senza usare le funzioni che controlla.

Quando una prova fallisce stampa il suo numero: si ripete con

    DELIR_SECRET_SEED=<numero> pytest tests/eventlog/test_secret.py

Un fallimento e' un errore vero, anche se al giro dopo non torna: si ripete con quel
numero, si corregge e si aggiunge il caso alle prove del suo modulo.
"""

from __future__ import annotations

import csv
import io
import os
import random
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import fmean, median

import pytest

from backend.eventlog.comparisons import compare_groups
from backend.eventlog.discovery import discover
from backend.eventlog.documents import DocumentKind, document_cases, match_documents
from backend.eventlog.drawing import draw
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table, read_table
from backend.eventlog.rules import Rule, check_rules
from backend.eventlog.split import split_groups
from scripts.documents_reference import flat, outcomes
from tests.eventlog.test_discovery import _allows, build_petri_net

#: Quanti log nuovi per ogni prova.
ROUNDS = int(os.environ.get("DELIR_SECRET_ROUNDS") or 25)
START = datetime(2026, 1, 1)
HEADER = ("caso", "passo", "fine", "gruppo", "numero")
MAPPING = ColumnMapping(case_id=("caso",), activity=("passo",), end="fine", timestamps=TimestampFormat(timezone="UTC"))
#: Caso, passo, minuti dall'inizio, gruppo, numero del documento.
Row = tuple[str, str, int, str, str]


@pytest.fixture(params=range(ROUNDS))
def dice(request) -> random.Random:
    seed = int(os.environ.get("DELIR_SECRET_SEED") or secrets.randbelow(10**9))
    print(f"DELIR_SECRET_SEED={seed}")
    return random.Random(seed)


def _read(rows: list[Row]):
    table = Table(HEADER, tuple((case, step, (START + timedelta(minutes=at)).isoformat(), group, number) for case, step, at, group, number in rows))
    log, _ = apply_mapping(table, MAPPING)
    return log, table


def _random_rows(dice: random.Random, steps: str, *, cases: int = 60, longest: int = 7) -> list[Row]:
    """Casi senza regola, con momenti tutti diversi: due passi alla stessa ora hanno prove loro."""
    rows: list[Row] = []
    for case in range(cases):
        group = dice.choice(("nord", "sud", "isole"))
        moments = sorted(dice.sample(range(300_000), dice.randint(1, longest)))
        rows += [(f"c{case}", dice.choice(steps), at, group, "") for at in moments]
    dice.shuffle(rows)
    return rows


def _by_case(rows: list[Row]) -> dict[str, list[Row]]:
    cases = defaultdict(list)
    for row in sorted(rows, key=lambda row: row[2]):
        cases[row[0]].append(row)
    return dict(cases)


# M1. Confronti e tempi ---------------------------------------------------------


def test_m1_times_and_repeats(dice: random.Random) -> None:
    rows = [*_random_rows(dice, "abcd"), ("s", "a", 1, "sud", ""), ("s", "b", 5, "sud", ""), ("s", "d", 9, "sud", "")]
    cases = _by_case(rows)
    result = compare_groups(*_read(rows), MAPPING, closed_by=["d"], first="a", then="b")

    waits = []
    for events in cases.values():
        start = next((at for _, step, at, *_ in events if step == "a"), None)
        after = [at for _, step, at, *_ in events if start is not None and step == "b" and at > start]
        if after:
            waits.append((after[0] - start) * 60)
    assert result.transition is not None and result.transition.spread is not None
    spread = result.transition.spread
    assert spread.cases == len(waits)
    assert (spread.typical, spread.average) == pytest.approx((median(waits), fmean(waits)))

    names = [Counter(step for _, step, *_ in events) for events in cases.values()]
    assert result.repeated_cases == sum(max(name.values()) > 1 for name in names)
    assert {repeat.activity: (repeat.cases, repeat.extra) for repeat in result.repeats} == {
        step: (sum(name[step] > 1 for name in names), sum(max(name[step] - 1, 0) for name in names))
        for step in "abcd" if any(name[step] > 1 for name in names)
    }
    assert result.concluded == sum(name["d"] > 0 for name in names)


# M2. Nessuna riga persa --------------------------------------------------------


def test_m2_no_row_disappears(dice: random.Random) -> None:
    lines, good = [], Counter[str]()
    broken = 0
    for number in range(dice.randint(50, 300)):
        case = f'ordine "{number % 40}"; è, l\'unico'
        kind = dice.random()
        when = (START + timedelta(minutes=number)).isoformat()
        if kind < 0.1:
            lines.append([case, "Passo", dice.choice(["ieri", "31/31/2026", "2026-13-01"]), "", ""])
            broken += 1
        elif kind < 0.2:
            lines.append([dice.choice(["", "  "]), "Passo", when, "", ""])
            broken += 1
        else:
            lines.append([case, dice.choice(["Crea; ordine", 'Paga "subito"', "Riga\ndoppia"]), when, "", ""])
            good[case] += 1
    out = io.StringIO()
    csv.writer(out, delimiter=dice.choice(",;\t|"), lineterminator=dice.choice(["\n", "\r\n"])).writerows([HEADER, *lines])
    encoding = dice.choice(["utf-8", "utf-8-sig", "cp1252"])

    log, quality = apply_mapping(read_table("prova.csv", out.getvalue().encode(encoding)), MAPPING)
    assert (quality.rows_read, quality.rows_excluded) == (len(lines), broken)
    assert {case: len(events) for case, events in log.cases().items()} == good


# M3. Regole --------------------------------------------------------------------


def test_m3_rules(dice: random.Random) -> None:
    # Ogni caso comincia dall'ordine e finisce con il pagamento: nessuno e' aperto o tagliato.
    rows: list[Row] = []
    for case in range(60):
        moments = sorted(dice.sample(range(300_000), dice.randint(2, 7)))
        steps = ["ordine", *(dice.choice("abc") for _ in moments[2:]), "paga"]
        rows += [(f"c{case}", step, at, "", "") for step, at in zip(steps, moments, strict=True)]
    rows += [("s", step, at, "", "") for at, step in enumerate(("ordine", "a", "b", "c", "paga"))]
    limit = dice.randint(1, 60)
    asked = [
        Rule(kind="must_happen", step="a"), Rule(kind="must_not_happen", step="b"), Rule(kind="at_most", step="c", times=1),
        Rule(kind="before", step="a", other="b"), Rule(kind="after", step="a", other="b", within_days=limit),
    ]
    want: list[Counter[str]] = [Counter() for _ in asked]
    for events in _by_case(rows).values():
        when = {step: [at for _, name, at, *_ in events if name == step] for step in "abc"}
        want[0]["respected" if when["a"] else "violated"] += 1
        want[1]["violated" if when["b"] else "respected"] += 1
        want[2]["violated" if len(when["c"]) > 1 else "respected"] += 1
        want[3]["not_applicable" if not when["b"] else "respected" if when["a"] and when["a"][0] < when["b"][0] else "violated"] += 1
        kept = [any(at < later <= at + limit * 1440 for later in when["b"]) for at in when["a"]]
        want[4]["not_applicable" if not kept else "respected" if all(kept) else "violated"] += 1

    report = check_rules(*_read(rows), MAPPING, rules=asked, closed_by=("paga",))
    assert [Counter({key: n for key, n in result.counts.items() if n}) for result in report.results] == want


# M4. Un disegno per gruppo -----------------------------------------------------


def test_m4_every_group_and_every_case_is_in_its_drawing(dice: random.Random) -> None:
    # Log piccoli: per essere certi che il disegno ammetta un caso si prova ogni sua strada.
    rows = _random_rows(dice, "abcd"[: dice.randint(2, 4)], cases=18, longest=5)
    log, table = _read(rows)
    cases = _by_case(rows)

    result = split_groups(log, table, MAPPING, column="gruppo", detail="detailed")
    assert {group.value: group.cases for group in result.groups} == Counter(events[0][3] for events in cases.values())
    assert sum(group.cases for group in result.groups) + result.ungrouped_cases == len(cases)

    for value in {group.value for group in result.groups}:
        traces = Counter(tuple(step for _, step, *_ in events) for events in cases.values() if events[0][3] == value)
        drawing = draw(discover(traces), name="Prova")
        net = build_petri_net(drawing.xml, relevant_elements=drawing.elements.values())
        assert all(_allows(net, [drawing.elements[step] for step in trace]) for trace in traces)


# M5. Consegne, fatture e pagamenti ---------------------------------------------

DOCUMENTS = (("consegna", "annulla consegna"), ("fattura", "annulla fattura"), ("paga", None))


def test_m5_every_outcome_without_a_number(dice: random.Random) -> None:
    steps = [name for pair in DOCUMENTS for name in pair if name]
    rows: list[Row] = [("tutti", step, at, "", "") for at, step in enumerate(steps)]
    for case in range(80):
        moments = sorted(dice.sample(range(300_000), dice.randint(1, 8)))
        rows += [(f"c{case}", dice.choices(steps, weights=[4, 1, 4, 1, 4])[0], at, "", "") for at in moments]
    report = match_documents(*_read(rows), MAPPING, kinds=[DocumentKind(*pair) for pair in DOCUMENTS])

    assert flat(report) == outcomes([(case, step, START.timestamp() + at * 60) for case, step, at, *_ in rows], DOCUMENTS)


def test_m5_the_number_of_the_document_finds_the_true_links(dice: random.Random) -> None:
    """Qui il vero abbinamento lo sa chi genera i dati: DeliR lo ritrova dai numeri."""
    rows: list[Row] = []
    twice, alone = set(), 0
    for case in range(40):
        for document in range(dice.randint(2, 4)):
            number, at = f"{case}/{document}", dice.randrange(100_000)
            rows.append((f"c{case}", "fattura", at, "", number))
            payments = dice.choices([0, 1, 2], weights=[1, 6, 1])[0]
            alone += payments == 0
            if payments == 2:
                twice.add(f"c{case}")
            rows += [(f"c{case}", "paga", at + dice.randint(1, 90_000), "", number) for _ in range(payments)]
    # La fine del file: dopo, nessuna fattura e' ancora in attesa.
    rows += [("fine", "altro", 10_000_000 + at, "", "") for at in range(5)]
    dice.shuffle(rows)
    log, table = _read(rows)
    kinds = [DocumentKind("fattura"), DocumentKind("paga")]

    pair = match_documents(log, table, MAPPING, kinds=kinds, reference="numero").pairs[0]
    assert {item.outcome for item in pair.outcomes} <= {"reference", "no_second"}
    assert sum(item.firsts for item in pair.outcomes if item.outcome == "no_second") == alone
    total, page = document_cases(log, table, MAPPING, kinds=kinds, reference="numero", pair=0, finding="repeated", offset=0, limit=100)
    assert (total, {found.case_id for found in page}) == (len(twice), twice)
