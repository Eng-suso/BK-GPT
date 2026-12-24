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
from backend.eventlog.diagnostics import diagnose
from backend.eventlog.documents import DocumentKind, document_cases, match_documents
from backend.eventlog.drawing import draw
from backend.eventlog.links import find_link, link_cases, read_codes
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.measured import WorkingTime
from backend.eventlog.readers import Table, read_table
from backend.eventlog.rules import Rule, RuleCondition, check_rules
from backend.eventlog.split import split_groups
from backend.eventlog.timings import measure_times
from backend.simulation.drawing_effects import rule_effect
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


def _random_rows(dice: random.Random, steps: str, *, cases: int = 60) -> list[Row]:
    """Casi senza regola, con momenti tutti diversi: due passi alla stessa ora hanno prove loro."""
    rows: list[Row] = []
    for case in range(cases):
        group = dice.choice(("nord", "sud", "isole"))
        moments = sorted(dice.sample(range(300_000), dice.randint(1, 7)))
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
        group, number = dice.choice(("nord", "sud")), dice.choice(("1", "2"))
        rows += [(f"c{case}", step, at, group, number) for step, at in zip(steps, moments, strict=True)]
    rows += [("s", step, at, "nord", "1") for at, step in enumerate(("ordine", "a", "b", "c", "paga"))]
    limit = dice.randint(1, 60)
    asked = [
        Rule(kind="must_happen", step="a"), Rule(kind="must_not_happen", step="b"), Rule(kind="at_most", step="c", times=1),
        Rule(kind="before", step="a", other="b"), Rule(kind="after", step="a", other="b", within_days=limit),
        Rule(kind="before", step="a", other="b", each=True),
        Rule(kind="must_happen", step="a", when=RuleCondition(column="gruppo", operator="is", value="nord"),
             also=(RuleCondition(column="numero", operator="is_not", value="1"),)),
        Rule(kind="not_together", step="a", other="b"), Rule(kind="right_after", step="a", other="b"),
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
        covered = all(sum(at < later for at in when["a"]) > place for place, later in enumerate(sorted(when["b"])))
        want[5]["not_applicable" if not when["b"] else "respected" if covered else "violated"] += 1
        mine = events[0][3] == "nord" and events[0][4] != "1"
        want[6]["not_applicable" if not mine else "respected" if when["a"] else "violated"] += 1
        want[7]["violated" if when["a"] and when["b"] else "respected" if when["a"] or when["b"] else "not_applicable"] += 1
        names = [name for _, name, *_ in events]
        nexts = [following for name, following in zip(names, names[1:], strict=False) if name == "a"]
        want[8]["not_applicable" if not nexts else "respected" if set(nexts) == {"b"} else "violated"] += 1

    report = check_rules(*_read(rows), MAPPING, rules=asked, closed_by=("paga",))
    assert [Counter({key: n for key, n in result.counts.items() if n}) for result in report.results] == want


# M4. Un disegno per gruppo -----------------------------------------------------


def test_m4_every_case_is_in_one_group(dice: random.Random) -> None:
    rows = _random_rows(dice, "abcd", cases=180)
    cases = _by_case(rows)

    result = split_groups(*_read(rows), MAPPING, column="gruppo", detail="balanced")
    assert {group.value: group.cases for group in result.groups} == Counter(events[0][3] for events in cases.values())
    assert result.ungrouped_cases == result.other_groups == 0


def test_m4_two_columns_make_the_groups_together(dice: random.Random) -> None:
    rows: list[Row] = []
    for case in range(300):
        group, number = dice.choice(("nord", "sud", "")), dice.choice(("1", "2"))
        rows += [(f"c{case}", step, case * 100 + at, group, number) for at, step in enumerate(dice.choices("abcd", k=4))]
    pairs = Counter((events[0][3], events[0][4]) for events in _by_case(rows).values())
    want = {f"{group} · {number}": count for (group, number), count in pairs.items() if group and count >= 10}

    result = split_groups(*_read(rows), MAPPING, column="gruppo", also=("numero",), detail="balanced")
    assert {group.value: group.cases for group in result.groups} == want
    assert result.ungrouped_cases == sum(count for (group, _), count in pairs.items() if not group)


def test_m4_the_full_drawing_admits_every_case(dice: random.Random) -> None:
    # Pochi percorsi diversi: per essere certi che il disegno ne ammetta uno si prova ogni sua strada.
    steps = "abcd"[: dice.randint(2, 4)]
    traces = Counter({tuple(dice.choices(steps, k=dice.randint(1, 6))): dice.randint(1, 50) for _ in range(dice.randint(1, 7))})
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


def test_core_m5_the_totals_of_every_case(dice: random.Random) -> None:
    """Il saldo rifatto da capo: chi supera, chi resta sotto, chi torna solo alla fine."""
    rows: list[Row] = []
    expected: Counter[str] = Counter()
    for case in range(60):
        moments = sorted(dice.sample(range(300_000), dice.randint(2, 6)))
        documents = [(dice.choice(("fattura", "paga")), at, dice.randint(1, 4)) for at in moments]
        rows += [(f"c{case}", step, at, "", str(amount)) for step, at, amount in documents]
        if {step for step, *_ in documents} != {"fattura", "paga"}:
            continue
        running, highest = 0, 0
        for step, _, amount in documents:
            running += amount if step == "paga" else -amount
            highest = max(highest, running)
        expected["over" if running > 0 else "under" if running < 0 else "ahead" if highest > 0 else "balanced"] += 1
    kinds = [DocumentKind("fattura"), DocumentKind("paga")]
    balance = match_documents(*_read(rows), MAPPING, kinds=kinds, amount="numero").pairs[0].balance
    assert balance is not None and balance.unknown == 0
    assert {name: getattr(balance, name) for name in ("over", "under", "ahead", "balanced")} == {name: expected[name] for name in ("over", "under", "ahead", "balanced")}


def test_core_m6_the_batches_of_every_activity(dice: random.Random) -> None:
    """Lotti messi apposta: quanti, quanto grandi e quanto distanti lo sa chi scrive i dati."""
    every, size, runs = dice.randint(60, 5000), dice.randint(3, 12), dice.randint(3, 15)
    rows: list[Row] = [(f"c{run}/{case}", "paga", 10 + run * every, "", "") for run in range(runs) for case in range(size)]
    # Fuori dai lotti: ognuna in un minuto suo.
    alone = dice.randint(20, 60)
    rows += [(f"solo{one}", "paga", 10_000_000 + 3 * one, "", "") for one in range(alone)]
    dice.shuffle(rows)
    log, table = _read(rows)
    [found] = diagnose(log, table, MAPPING).recurrences
    assert (found.batches, found.batch_size, found.batch_every) == (runs, size, every * 60)
    assert found.batched_share == pytest.approx(runs * size / (runs * size + alone))


def test_m5b_the_passage_between_two_logs(dice: random.Random) -> None:
    """Due file che nascono dallo stesso elenco di ordini: chi li ha scritti sa quali passano e quando."""
    truth: dict[str, tuple[str, str]] = {}
    first: list[Row] = []
    second: list[Row] = []
    waits = []
    for n in range(dice.randint(30, 80)):
        order, begins = f"PO{70000 + n * dice.randint(1, 3) + n * 1000}", dice.randrange(300_000)
        ends = begins + dice.randint(10, 5_000)
        first += [(f"ACQ/{n}", "a", begins, "", order), (f"ACQ/{n}", "b", ends, "", order)]
        kind = dice.choices(("after", "during", "before", "alone"), (12, 1, 1, 2))[0]
        if kind == "alone":
            continue
        starts = {"after": ends + dice.randint(0, 9_000), "during": ends - dice.randint(1, ends - begins), "before": begins - dice.randint(1, 900)}[kind]
        truth[f"MAG/{n}"] = kind, f"ACQ/{n}"
        if kind == "after":
            waits.append((starts - ends) * 60)
        # Scritto come lo scriverebbe un altro sistema.
        second += [(f"MAG/{n}", "x", starts, "", f" {order.lower()}"), (f"MAG/{n}", "y", starts + dice.randint(0, 800), "", order)]
    dice.shuffle(first)
    dice.shuffle(second)
    one, other = (read_codes(*_read(rows), MAPPING) for rows in (first, second))
    # L'ordine della domanda non cambia la risposta.
    link, swapped = find_link(one, other)
    turned, turned_swapped = find_link(other, one)
    assert link == turned and swapped is False and turned_swapped is True

    kinds = Counter(kind for kind, _ in truth.values())
    # Il verso e' chiaro se almeno quattro ordini su cinque cominciano dal primo file: il caso puo' darne di meno.
    order = "clear" if kinds["before"] * 5 <= len(truth) else "mixed"
    assert (link.order, link.after, link.during, link.before) == (order, kinds["after"], kinds["during"], kinds["before"])
    assert link.wait.typical == pytest.approx(median(waits)) and link.wait.average == pytest.approx(fmean(waits))
    assert link.received.linked == link.received.cases == len(truth)
    for side in (link.sent, link.received):
        assert side.linked + side.missing + side.outside + side.uncoded == side.cases
    for finding in ("after", "during", "before"):
        rows = link_cases(one, other, columns=None, finding=finding)
        assert len(rows) == kinds[finding]
        assert {(row.second_case, row.first_case) for row in rows} == {
            (case, origin) for case, (kind, origin) in truth.items() if kind == finding
        }
    lost = link_cases(one, other, columns=None, finding="not_arrived")
    assert not {row.first_case for row in lost} & {origin for _, origin in truth.values()}


def test_m5b_unrelated_logs_are_not_linked(dice: random.Random) -> None:
    """Stesse colonne, stessi progressivi e sedi, ma nessun oggetto in comune."""
    def rows(prefix: str) -> list[Row]:
        return [(f"{n + 1}", dice.choice("ab"), dice.randrange(300_000), f"sede {dice.randint(1, 4)}", f"{prefix}{dice.randrange(10**6):06d}")
                for n in range(60) for _ in range(dice.randint(1, 3))]

    assert find_link(read_codes(*_read(rows("AX")), MAPPING), read_codes(*_read(rows("BY")), MAPPING)) is None


# M7. La proposta disegnata, sui casi simulati -----------------------------------


def test_m7_the_rules_before_and_after_the_change(dice: random.Random) -> None:
    """La proposta toglie un passo e ne rinomina un altro: l'esito e' quello contato a mano sui due elenchi."""
    names = {"a": "Verifica", "b": "Firma", "c": "Archivia"}
    gone = dice.choice([None, "a", "b"])

    def cases(steps: str) -> list[Row]:
        # Tutti passano da «inizio»: un caso senza passi non lascerebbe righe da nessuna parte.
        rows = []
        for case in range(60):
            moments = sorted(dice.sample(range(300_000), dice.randint(1, 5)))
            rows += [(f"c{case}", step, at, "", "") for step, at in zip(["inizio", *(dice.choice(steps) for _ in moments[1:])], moments, strict=True)]
        return rows

    today = cases("abc")
    proposed = cases("".join(step for step in "abc" if step != gone))
    log, _ = _read(today)
    other, _ = _read([(case, names.get(step, step), *rest) for case, step, *rest in proposed])  # type: ignore[misc]
    in_proposed = {step: name for step, name in names.items() if step != gone}

    def count(rows: list[Row], kind: str) -> tuple[int, int]:
        broken = asked = 0
        for events in _by_case(rows).values():
            when = {step: [at for _, name, at, *_ in events if name == step] for step in "abc"}
            if kind == "must_happen":
                asked, broken = asked + 1, broken + (not when["a"])
            elif kind == "at_most":
                asked, broken = asked + 1, broken + (len(when["a"]) > 1)
            elif kind == "before" and when["b"]:
                asked, broken = asked + 1, broken + (not when["a"] or min(when["a"]) > min(when["b"]))
            elif kind == "after" and when["a"]:
                asked, broken = asked + 1, broken + (not when["b"] or max(when["b"]) < max(when["a"]))
        return broken, asked

    for rule in (Rule(kind="must_happen", step="a"), Rule(kind="at_most", step="a", times=1),
                 Rule(kind="before", step="a", other="b"), Rule(kind="after", step="a", other="b")):
        found = rule_effect(rule, log, other, in_today=lambda step: step, in_proposed=in_proposed.get)
        before, after = count(today, rule.kind), count(proposed, rule.kind)
        assert found.today is not None and found.proposed is not None
        assert (found.today.violated, found.today.cases) == before
        assert (found.proposed.violated, found.proposed.cases) == after
        assert (found.status == "kept") == (after[0] == 0 and (after[1] > 0 or before[1] == 0))
        if after[0] and not before[0]:
            assert found.status == "broken"


def test_populations_and_times_match_an_independent_count(dice: random.Random) -> None:
    rows: list[Row] = []
    for case in range(400):
        group = dice.choice(("nord", "sud"))
        rows += [(f"c{case}", step, case * 100 + at, group, "1") for at, step in enumerate(dice.choices("abcdx", k=dice.randint(1, 6)))]
    want: Counter[str] = Counter()
    waits: dict[str, list[int]] = {"nord": [], "sud": []}
    for events in _by_case(rows).values():
        steps = [event[1] for event in events]
        last = next((step for step in reversed(steps) if step in "dx"), None)
        want["open" if last is None else "cancelled" if last == "x" else "concluded"] += 1
        if last == "d" and "a" in steps and "b" in steps[steps.index("a"):]:
            waits[events[0][3]].append(steps.index("b", steps.index("a")) - steps.index("a"))

    result = measure_times(
        *_read(rows), MAPPING, pairs=[("a", "b")], population="concluded",
        closed_by=["d"], cancelled_by=["x"], group_by=["gruppo"],
    )
    assert result.populations == want
    found = {segment.value: segment for segment in result.pairs[0].segments}
    unit = _read([("c", "a", 0, "g", "1"), ("c", "b", 1, "g", "1")])[0].events
    second = (unit[1].end - unit[0].end).total_seconds()
    for group, measured in waits.items():
        assert found[group].measured == len(measured)
        if len(measured) >= 10:
            assert found[group].spread is not None and found[group].spread.average == pytest.approx(second * sum(measured) / len(measured))


def test_working_time_matches_a_count_of_every_minute(dice):
    """Orari a caso, anche sovrapposti: il calcolo a formula contro il conto minuto per minuto."""
    windows = []
    for _ in range(dice.randint(1, 8)):
        day, begin = dice.randrange(7), dice.randrange(0, 1380)
        windows.append((day * 1440 + begin, day * 1440 + dice.randint(begin + 1, 1440)))
    calendar = WorkingTime([(start * 60, end * 60) for start, end in windows])
    first = datetime(2026, 1, 1) + timedelta(minutes=dice.randrange(100_000))
    for _ in range(5):
        end = first + timedelta(minutes=dice.randrange(20_000))
        minutes = 0
        moment = first
        while moment < end:
            of_week = moment.weekday() * 1440 + moment.hour * 60 + moment.minute
            minutes += any(a <= of_week < b for a, b in windows)
            moment += timedelta(minutes=1)
        assert calendar.between(first, end) == minutes * 60
