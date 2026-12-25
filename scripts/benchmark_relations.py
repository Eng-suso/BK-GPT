"""Il motore quando un ordine ha piu' fatture, una fattura piu' ordini, o tutte e due le cose.

Il Process Discovery Contest ha un identificativo solo per caso: misura l'1:1 e basta. Qui ogni seme e' un'azienda con
due oggetti, ordini e fatture, ognuno con il suo processo casuale. La fattura comincia dopo un certo passo dei suoi
ordini, e l'ordine va avanti quando le sue fatture sono finite. Le stesse regole si provano con quattro relazioni.

La domanda e' una per tutte: questo ordine, con le sue fatture, e' regolare? Meta' degli ordini di prova lo e';
negli altri e' sbagliato l'ordine, una fattura, o una fattura cominciata prima del tempo, un terzo per tipo.

- ``unico``: un caso e' un ordine con dentro tutte le sue fatture, come oggi quando si indica una colonna sola;
- ``coppie``: un caso e' un ordine con una sua fattura; l'ordine e' regolare se lo sono tutte le sue coppie.

    uv run python -m scripts.benchmark_relations [--from 0] [--companies 24] [--api http://127.0.0.1:8000]

Con ``--api`` tutto passa dal prodotto acceso: un file per l'azienda, il processo disegnato da DeliR, e gli ordini di
prova letti nella conformita'. Senza, lavora il motore da solo.
"""

from __future__ import annotations

import argparse
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from statistics import fmean
from typing import Literal

from backend.eventlog.discovery import Block, Trace
from backend.eventlog.habits import learn
from backend.eventlog.paths import Paths
from backend.eventlog.split import _drawn
from backend.eventlog.trial import alterations
from scripts.benchmark_generated import _process, _run, _wrong_cases
from scripts.benchmark_pdc import START, Delir

RELATIONS = ("1:1", "1:n", "n:1", "n:m")
WAYS = ("unico", "coppie")
_TRAINING, _TESTED, _MOST = 1_000, 60, 4
Fault = Literal["ordine", "fattura", "attesa"]
FAULTS: tuple[Fault, ...] = ("ordine", "fattura", "attesa")


@dataclass(frozen=True, slots=True)
class Order:
    """Un ordine visto dai suoi eventi: gli ordini della stessa fattura ne vedono gli stessi passi."""

    #: Ogni passo, e di quale fattura e': ``None`` se e' dell'ordine.
    events: tuple[tuple[str, int | None], ...]
    #: Che cosa non va, se qualcosa non va.
    fault: Fault | None = None

    def whole(self) -> list[Trace]:
        return [tuple(step for step, _ in self.events)]

    def pairs(self) -> list[Trace]:
        bills = sorted({bill for _, bill in self.events if bill is not None})
        return [tuple(step for step, of in self.events if of in (None, bill)) for bill in bills] or self.whole()


class Company:
    def __init__(self, seed: int, relation: str) -> None:
        self.draw = random.Random(seed)  # noqa: S311 - un campione ripetibile, non un segreto
        self.relation = relation
        count = self.draw.randint(6, 14), self.draw.randint(4, 10)
        self.order, self.bill = (
            Block("sequence", 1, children=_process([f"{kind}{n:02}" for n in range(size)], self.draw).children)
            for kind, size in zip(("Ordine ", "Fattura "), count, strict=True)
        )
        #: Le fatture partono dopo questi blocchi dell'ordine.
        self.before = self.draw.randint(1, len(self.order.children) - 1)
        self.wrong = {"ordine": _wrong_cases(self.order, None, self.draw), "fattura": _wrong_cases(self.bill, None, self.draw)}

    def group(self, fault: Fault | None = None) -> list[Order]:
        """Ordini legati fra loro da fatture in comune. Se c'e' un errore, e' nel primo o in una sua fattura."""
        draw = self.draw
        orders = draw.randint(1, _MOST) if self.relation in ("n:1", "n:m") else 1
        bills = draw.randint(1, _MOST) if self.relation in ("1:n", "n:m") else 1
        linked = {(order, bill) for order in range(orders) for bill in range(bills) if draw.random() < 0.6}
        linked |= {(order, draw.randrange(bills)) for order in range(orders)} | {(draw.randrange(orders), bill) for bill in range(bills)}
        linked.add((0, 0))
        paths = [self._bill() for _ in range(bills)]
        if fault == "fattura":
            paths[0] = draw.choice(self.wrong["fattura"])
        # Le fatture procedono insieme: ogni ordine vede i passi delle sue, nell'ordine in cui sono successi.
        turns = [bill for bill, path in enumerate(paths) for _ in path]
        draw.shuffle(turns)
        waiting = [iter(path) for path in paths]
        happened = [(next(waiting[bill]), bill) for bill in turns]
        return [
            self._order([(step, bill) for step, bill in happened if (order, bill) in linked], fault if order == 0 else None)
            for order in range(orders)
        ]

    def _order(self, bills: list[tuple[str, int]], fault: Fault | None) -> Order:
        first, then = ([
            step for child in part for step in _run(child, self.draw, None, {})
        ] for part in (self.order.children[:self.before], self.order.children[self.before:]))
        if fault == "ordine":
            path = self.draw.choice(self.wrong["ordine"])
            # Le fatture stanno dove sarebbero state: dopo i passi della prima parte.
            known = {step for child in self.order.children[:self.before] for step in child.steps()}
            at = max((place + 1 for place, step in enumerate(path) if step in known), default=0)
            first, then = list(path[:at]), list(path[at:])
        events: list[tuple[str, int | None]] = [*((step, None) for step in first), *bills, *((step, None) for step in then)]
        if fault == "attesa":
            early = next(at for at, (_, bill) in enumerate(events) if bill == 0)
            events.insert(self.draw.randrange(max(len(first), 1)), events.pop(early))
        return Order(tuple(events), fault)

    def _bill(self) -> Trace:
        while True:
            if path := tuple(_run(self.bill, self.draw, None, {})):
                return path

    def orders(self) -> list[Order]:
        found: list[Order] = []
        while len(found) < _TRAINING:
            found += self.group()
        return found[:_TRAINING]


def measure(seed: int, relation: str) -> list[dict]:
    company = Company(seed, relation)
    training = company.orders()
    good = [company.group()[0] for _ in range(_TESTED)]
    # Un inizio facoltativo puo' essere vuoto: allora non c'e' niente da aspettare e l'errore non c'e'.
    bad = [company.group(FAULTS[at % len(FAULTS)])[0] for at in range(_TESTED)]
    found = []
    for way in WAYS:
        def cases(order: Order, way: str = way) -> list[Trace]:
            return order.pairs() if way == "coppie" else order.whole()

        log = Counter(case for order in training for case in cases(order))
        if seed % 2:  # Un'azienda su due registra male un caso ogni dieci.
            errors = random.Random(seed).sample(sorted(log.elements()), log.total() // 10)  # noqa: S311
            log -= Counter(errors)
            log += Counter(alterations(errors, 1))
        paths = Paths(_drawn(log, "detailed"))
        habits = learn(log, follows=paths.admits)

        def regular(order: Order) -> bool:
            return all(paths.admits(case) and not habits.unusual(case) for case in cases(order))  # noqa: B023

        caught: dict[str, list[bool]] = defaultdict(list)
        for order in bad:
            assert order.fault is not None
            caught[order.fault].append(not regular(order))
        found.append({
            "relazione": relation, "modo": way, "seme": seed, "P": fmean(map(regular, good)),
            "N": fmean(hit for hits in caught.values() for hit in hits), **{fault: fmean(caught[fault]) for fault in FAULTS},
        })
    return found


def to_csv(orders: list[Order]) -> bytes:
    """Un file solo, come lo esporta un gestionale: ordine, fattura se la riga e' di una fattura, passo e momento."""
    rows = ["Ordine,Fattura,Passo,Momento"]
    for at, order in enumerate(orders):
        begin = START + timedelta(days=at % 300)
        for minute, (step, bill) in enumerate(order.events):
            document = "" if bill is None else f"F{at}-{bill}"
            rows.append(f"O{at},{document},{step},{(begin + timedelta(minutes=minute)).strftime('%Y-%m-%d %H:%M')}")
    return "\n".join(rows).encode()


def measure_product(api: str, seed: int, relation: str) -> list[dict]:
    company = Company(seed, relation)
    training = company.orders()
    good = [company.group()[0] for _ in range(_TESTED)]
    bad = [company.group(FAULTS[at % len(FAULTS)])[0] for at in range(_TESTED)]
    found = []
    for way in WAYS:
        mapping: dict[str, object] = {
            "case_id": ["Ordine"], "activity": ["Passo"], "end": "Momento", "timestamps": {"pattern": "%Y-%m-%d %H:%M"},
        }
        if way == "coppie":
            mapping["document"] = "Fattura"
        with Delir(api) as delir:
            source = delir.load(delir.new_process(), "azienda.csv", to_csv(training), mapping)
            made = delir.call("POST", f"/event-logs/{source}/processes", json={"name": "Ordini", "detail": "detailed"})
            delir.wait(made["event_log"]["id"])
            tested = delir.load(made["process"]["id"], "prova.csv", to_csv([*good, *bad]), mapping)
            votes, _ = delir.distances(tested, paired=False)
        regular = [votes[f"O{at}"] == (0, 0) for at in range(len(votes))]
        caught: dict[str, list[bool]] = defaultdict(list)
        for order, passed in zip(bad, regular[_TESTED:], strict=True):
            assert order.fault is not None
            caught[order.fault].append(not passed)
        found.append({
            "relazione": relation, "modo": way, "seme": seed, "P": fmean(regular[:_TESTED]),
            "N": fmean(hit for hits in caught.values() for hit in hits), **{fault: fmean(caught[fault]) for fault in FAULTS},
        })
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="first", type=int, default=0)
    parser.add_argument("--companies", type=int, default=24)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--api", help="misura sul prodotto acceso a questo indirizzo")
    args = parser.parse_args()
    asked = [(seed, relation) for relation in RELATIONS for seed in range(args.first, args.first + args.companies)]
    if args.api:
        found = [one for seed, relation in asked for one in measure_product(args.api, seed, relation)]
    else:
        with ProcessPoolExecutor(args.workers) as pool:
            found = [one for some in pool.map(measure, *zip(*asked, strict=True)) for one in some]
    print("relazione modo      F     P     N   | trovati: ordine fattura attesa")
    for relation in RELATIONS:
        for way in WAYS:
            ones = [one for one in found if (one["relazione"], one["modo"]) == (relation, way)]
            f = fmean(2 * one["P"] * one["N"] / ((one["P"] + one["N"]) or 1) for one in ones)
            shown = [f, *(fmean(one[key] for one in ones) for key in ("P", "N", *FAULTS))]
            print(f"{relation:9} {way:7}", " ".join(f"{100 * value:5.1f}" for value in shown), flush=True)


if __name__ == "__main__":
    main()
