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

Con ``--public`` i casi vengono da log pubblici a piu' oggetti (``fetch_datasets.py fetch ocel-order-management
ocel-procure-to-pay ocel-container-logistics``). Li' la verita' non c'e': casi veri mai visti contro gli stessi alterati.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from itertools import permutations
from statistics import fmean
from typing import Literal

from backend.eventlog.discovery import Block, Trace
from backend.eventlog.habits import learn
from backend.eventlog.paths import Paths
from backend.eventlog.split import _drawn
from backend.eventlog.trial import alterations
from scripts.benchmark_generated import _process, _run, _wrong_cases
from scripts.benchmark_pdc import START, Delir
from scripts.fetch_datasets import cache_dir

RELATIONS = ("1:1", "1:n", "n:1", "n:m")
WAYS = ("unico", "coppie")
_TRAINING, _TESTED, _MOST = 1_000, 60, 4
_PUBLIC = 300
#: Relazione, log di ``datasets/manifest.json``, chi e' il caso e chi il documento. Tutti log di sviluppo.
PUBLIC = (
    ("1:n", "ocel-order-management", "orders", "items"),
    ("n:1", "ocel-order-management", "items", "packages"),
    ("1:n", "ocel-procure-to-pay", "quotation", "purchase_order"),
    ("1:n", "ocel-procure-to-pay", "purchase_order", "goods receipt"),
    ("1:1", "ocel-container-logistics", "Customer Order", "Transport Document"),
    ("1:n", "ocel-container-logistics", "Transport Document", "Container"),
    ("n:m", "ocel-container-logistics", "Transport Document", "Vehicle"),
)
Fault = Literal["ordine", "fattura", "attesa"]
FAULTS: tuple[Fault, ...] = ("ordine", "fattura", "attesa")


@dataclass(frozen=True, slots=True)
class Order:
    """Un ordine visto dai suoi eventi: gli ordini della stessa fattura ne vedono gli stessi passi."""

    #: Ogni passo, e di quale fattura e': ``None`` se e' dell'ordine.
    events: tuple[tuple[str, int | None], ...]
    #: Che cosa non va, se qualcosa non va.
    fault: Fault | None = None

    #: Quale evento e' ogni passo, se lo stesso evento riguarda piu' documenti: nel caso unico si legge una volta.
    ids: tuple[str, ...] = ()

    def whole(self) -> list[Trace]:
        first = {key: at for at, key in reversed(list(enumerate(self.ids)))}
        return [tuple(step for at, (step, _) in enumerate(self.events) if not self.ids or first[self.ids[at]] == at)]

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


def _public(relation: str, name: str, case_type: str, document_type: str) -> tuple[list[Order], list[Order], list[Order]]:
    """Un log pubblico a piu' oggetti: casi per imparare, casi veri mai visti, e gli stessi con un documento alterato.

    La verita' non si conosce: una alterazione vale solo se nessun documento vero del log ha quella strada.
    """
    payload = json.loads(next((cache_dir() / name).glob("*.json")).read_text(encoding="utf-8"))
    kinds = {one["id"]: one["type"] for one in payload["objects"]}
    events = [
        (one["id"], one["type"], {kind: sorted({link["objectId"] for link in one.get("relationships", []) if kinds.get(link["objectId"]) == kind})
                                  for kind in (case_type, document_type)})
        for one in sorted(payload["events"], key=lambda one: one["time"])
    ]
    # Un evento puo' citare insieme casi e documenti che non c'entrano fra loro (una nave parte con i container di
    # molti): valgono i legami dichiarati dal log, e gli eventi solo se non ne dichiara.
    declared = {frozenset((one["id"], link["objectId"])) for one in payload["objects"] for link in one.get("relationships", [])}
    documents: dict[str, set[str]] = defaultdict(set)
    for pair in declared:
        for case, one in permutations(pair, 2):
            if (kinds.get(case), kinds.get(one)) == (case_type, document_type):
                documents[case].add(one)
    if not documents:
        for _, _, linked in events:
            for case in linked[case_type]:
                documents[case].update(linked[document_type])
    owners: dict[str, set[str]] = defaultdict(set)
    for case, ones in documents.items():
        for one in ones:
            owners[one].add(case)
    # Un passo e' dell'ordine intero se di solito nomina tutti i suoi documenti; altrimenti e' di quelli che nomina.
    whole: dict[str, list[bool]] = defaultdict(list)
    for _, step, linked in events:
        for case in linked[case_type]:
            its = documents[case].intersection(linked[document_type])
            if len(documents[case]) > 1 or not its:
                whole[step].append(its in (set(), documents[case]))
    rows: dict[str, list[tuple[str, str, str | None]]] = defaultdict(list)
    for key, step, linked in events:
        of_case = bool(whole[step]) and fmean(whole[step]) > 0.5
        for case in linked[case_type]:
            its = [] if of_case else sorted(documents[case].intersection(linked[document_type]))
            rows[case] += [(key, step, one) for one in its or [None]]
        if not linked[case_type]:
            for one in linked[document_type]:
                for case in owners[one]:
                    rows[case].append((key, step, one))
    orders = []
    for ones in rows.values():
        number = {one: at for at, one in enumerate(dict.fromkeys(one for _, _, one in ones if one))}
        orders.append(Order(tuple((step, number.get(one or "")) for _, step, one in ones), ids=tuple(key for key, _, _ in ones)))
    draw = random.Random(relation)  # noqa: S311
    draw.shuffle(orders)
    real = {path for order in orders for path in order.pairs()}
    cut = len(orders) * 7 // 10
    good = orders[cut:][:_PUBLIC]
    bad = [found for order in good if (found := _altered(order, real, draw))]
    print(f"{name}: {case_type} con {fmean(len(ones) for ones in documents.values()):.1f} {document_type}, "
          f"{fmean(len(ones) for ones in owners.values()):.1f} {case_type} per {document_type}; {cut} casi, {len(good)} veri, {len(bad)} alterati")
    return orders[:cut], good, bad


def _altered(order: Order, real: set[Trace], draw: random.Random) -> Order | None:
    """Un passo di un documento solo tolto, ripetuto o spostato."""
    own = [at for at, (_, bill) in enumerate(order.events) if bill is not None]
    for _ in range(20 if own else 0):
        events, ids = list(order.events), list(order.ids)
        at = draw.choice(own)
        moved, key = events.pop(at), ids.pop(at)
        kind = draw.choice(("tolto", "ripetuto", "spostato"))
        for _ in range({"tolto": 0, "ripetuto": 2, "spostato": 1}[kind]):
            to = draw.randint(0, len(events))
            events.insert(to, moved)
            ids.insert(to, f"{key}-{len(events)}")
        found = Order(tuple(events), "fattura", tuple(ids))
        if events and any(path not in real for path in found.pairs()):
            return found
    return None


def measure_public(relation: str, name: str, case_type: str, document_type: str, api: str | None) -> list[dict]:
    training, good, bad = _public(relation, name, case_type, document_type)
    return [_judged(training, good, bad, relation, way, 0, api) for way in WAYS]


def measure(seed: int, relation: str, api: str | None = None) -> list[dict]:
    company = Company(seed, relation)
    training = company.orders()
    good = [company.group()[0] for _ in range(_TESTED)]
    # Un inizio facoltativo puo' essere vuoto: allora non c'e' niente da aspettare e l'errore non c'e'.
    bad = [company.group(FAULTS[at % len(FAULTS)])[0] for at in range(_TESTED)]
    return [_judged(training, good, bad, relation, way, seed, api) for way in WAYS]


def _judged(training: list[Order], good: list[Order], bad: list[Order], relation: str, way: str, seed: int, api: str | None) -> dict:
    regular = _in_product(training, [*good, *bad], way, api) if api else _in_engine(training, [*good, *bad], way, seed)
    caught: dict[str, list[bool]] = defaultdict(list)
    for order, passed in zip(bad, regular[len(good):], strict=True):
        assert order.fault is not None
        caught[order.fault].append(not passed)
    return {
        "relazione": relation, "modo": way, "seme": seed, "P": fmean(regular[:len(good)]),
        "N": fmean(hit for hits in caught.values() for hit in hits), **{fault: fmean(hits) for fault, hits in caught.items()},
    }


def _in_engine(training: list[Order], tested: list[Order], way: str, seed: int) -> list[bool]:
    def cases(order: Order) -> list[Trace]:
        return order.pairs() if way == "coppie" else order.whole()

    log = Counter(case for order in training for case in cases(order))
    if seed % 2:  # Un'azienda su due registra male un caso ogni dieci.
        errors = random.Random(seed).sample(sorted(log.elements()), log.total() // 10)  # noqa: S311
        log -= Counter(errors)
        log += Counter(alterations(errors, 1))
    drawing = _drawn(log, "detailed")
    paths = Paths(drawing)
    habits = learn(log, drawing=drawing)
    return [all(paths.admits(case) and not habits.unusual(case) for case in cases(order)) for order in tested]


def to_csv(orders: list[Order]) -> bytes:
    """Un file solo, come lo esporta un gestionale: ordine, fattura se la riga e' di una fattura, passo e momento."""
    rows = ["Ordine,Fattura,Passo,Momento"]
    for at, order in enumerate(orders):
        begin = START + timedelta(days=at % 300)
        for minute, (step, bill) in enumerate(order.events):
            document = "" if bill is None else f"F{at}-{bill}"
            rows.append(f"O{at},{document},{step},{(begin + timedelta(minutes=minute)).strftime('%Y-%m-%d %H:%M')}")
    return "\n".join(rows).encode()


def _in_product(training: list[Order], tested: list[Order], way: str, api: str) -> list[bool]:
    mapping: dict[str, object] = {
        "case_id": ["Ordine"], "activity": ["Passo"], "end": "Momento", "timestamps": {"pattern": "%Y-%m-%d %H:%M"},
    }
    if way == "coppie":
        mapping |= {"objects": [{"column": "Fattura", "name": "Fattura"}], "separate": "Fattura"}
    else:
        training, tested = ([Order(tuple((step, None) for step in order.whole()[0])) for order in ones] for ones in (training, tested))
    with Delir(api) as delir:
        source = delir.load(delir.new_process(), "azienda.csv", to_csv(training), mapping)
        made = delir.call("POST", f"/event-logs/{source}/processes", json={"name": "Ordini", "detail": "detailed"})
        delir.wait(made["event_log"]["id"])
        votes, _ = delir.distances(delir.load(made["process"]["id"], "prova.csv", to_csv(tested), mapping), paired=False)
    return [votes[f"O{at}"] == (0, 0) for at in range(len(tested))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="first", type=int, default=0)
    parser.add_argument("--companies", type=int, default=24)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--api", help="misura sul prodotto acceso a questo indirizzo")
    parser.add_argument("--public", action="store_true", help="i log pubblici a piu' oggetti invece delle aziende generate")
    args = parser.parse_args()
    asked = [(seed, relation) for relation in RELATIONS for seed in range(args.first, args.first + args.companies)]
    if args.public:
        for one in PUBLIC:
            for found in measure_public(*one, args.api):
                both = 2 * found["P"] * found["N"] / ((found["P"] + found["N"]) or 1)
                print(f"  {found['relazione']} {found['modo']:7} F {100 * both:.1f} P {100 * found['P']:.1f} N {100 * found['N']:.1f}", flush=True)
        return
    if args.api:
        found = [one for seed, relation in asked for one in measure(seed, relation, args.api)]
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
