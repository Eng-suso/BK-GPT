"""DeliR contro il vincitore della BPI Challenge 2019, con lo stesso metro sugli stessi casi.

Il vincitore (Diba, Remy, Pufahl) ha pubblicato sei disegni BPMN, uno per tipo di acquisto. Qui sono
trascritti dalle figure 3-8 del documento e misurati insieme a quelli che DeliR ricava dai dati:

- **trace fitness**: 1 - correzioni / (passi del caso + strada piu' corta del disegno), media sui casi.
  E' la formula dell'allineamento di ProM, lo strumento citato nel documento, che non scrive la formula.
  Contano tutti i passi del log, anche quelli che un disegno non ha;
- **precision**: escaping edges, su tutti i casi: quanto di cio' che il disegno permette succede davvero;
- **balance**: la media armonica delle due.

Documento: https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-6.pdf

    uv run python -m scripts.benchmark_bpic2019_winner BPI_Challenge_2019.xes [--group N] [--detail balanced]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter
from xml.etree.ElementTree import iterparse

from backend.eventlog.balance import balance, trace_fitness
from backend.eventlog.discovery import Block, Trace
from backend.eventlog.paths import Paths
from backend.eventlog.split import _drawn

NOTHING = Block("nothing", 1)


def _step(name: str) -> Block:
    return Block("step", 1, name)


def _made(kind, *parts: str | Block) -> Block:
    return Block(kind, 1, children=tuple(_step(part) if isinstance(part, str) else part for part in parts))


def _maybe(part: str | Block) -> Block:
    return _made("choice", part, NOTHING)


def _again(part: str) -> Block:
    return _made("loop", part, NOTHING)


REQUISITION, ORDER = "Create Purchase Requisition Item", "Create Purchase Order Item"
GOODS, SERVICE = "Record Goods Receipt", "Record Service Entry Sheet"
SENT, INVOICE, PAID = "Vendor creates invoice", "Record Invoice Receipt", "Clear Invoice"
UNBLOCK, MEMO, DELETE = "Remove Payment Block", "Vendor creates debit memo", "Delete Purchase Order Item"
QUANTITY, PRICE = "Change Quantity", "Change Price"
APPROVAL, CONFIRMED = "Change Approval for Purchase Order", "Receive Order Confirmation"
SRM = ("SRM: Created", "SRM: Complete", "SRM: Awaiting Approval", "SRM: Document Completed")
SRM_SENT = _made("parallel", "SRM: Ordered", "SRM: In Transfer to Execution Syst.")
CHANGED = "SRM: Change was Transmitted"

AFTER, BEFORE = "3-way match, invoice after GR", "3-way match, invoice before GR"
STANDARD, FRAMEWORK, EC = "Standard PO", "Framework order", "EC Purchase order"

#: Nome, sottogruppi del log, trace fitness pubblicata, figura trascritta.
WINNER: tuple[tuple[str, tuple[tuple[str, str], ...], float | None, Block], ...] = (
    ("Fattura prima della merce, Standard", ((BEFORE, STANDARD),), 0.85, _made(
        "sequence", _maybe(REQUISITION), ORDER, _made("choice", CONFIRMED, PRICE, NOTHING),
        _made("parallel", _made("sequence", _maybe(QUANTITY), _made("parallel", GOODS, INVOICE)), SENT),
        _maybe(UNBLOCK), PAID,
    )),
    ("Fattura dopo la merce, Standard e Framework", ((AFTER, STANDARD), (AFTER, FRAMEWORK)), 0.83, _made(
        "sequence", _maybe(REQUISITION), ORDER, _made("choice", DELETE, _made(
            "sequence",
            _made("choice", NOTHING, "Change Delivery Indicator", CONFIRMED, _made(
                "sequence", _maybe(APPROVAL), _made("choice", PRICE, _made("sequence", _maybe(MEMO), QUANTITY)),
            )),
            _made("parallel", SENT, _maybe(_again(SERVICE)), GOODS),
            _made("parallel", _maybe(UNBLOCK), INVOICE), PAID,
        )),
    )),
    ("Conto deposito", (("Consignment", STANDARD),), 0.97, _made(
        "sequence", _maybe(REQUISITION), ORDER, _made("choice", DELETE, _made(
            "sequence", _made("choice", NOTHING, CONFIRMED, QUANTITY), _again(GOODS),
        )),
    )),
    # Pubblicata sul log senza i cambi di approvazione, e per il disegno automatico, non per la figura.
    ("Senza controllo della consegna", (("2-way match", FRAMEWORK),), 0.972, _made(
        "sequence", SENT, _again(ORDER), APPROVAL, INVOICE, _maybe(PAID),
    )),
    ("Fattura prima della merce, EC", ((BEFORE, EC),), None, _made(
        "sequence", _maybe(MEMO), *SRM, SRM_SENT, _made("parallel", ORDER, CHANGED), SENT, _maybe(PRICE),
        GOODS, INVOICE, _maybe(UNBLOCK), PAID,
    )),
    ("Fattura dopo la merce, EC", ((AFTER, EC),), 0.84, _made(
        "sequence", _made(
            "parallel", _made("sequence", *SRM, SRM_SENT, CHANGED, _made("parallel", _maybe(SERVICE), GOODS)),
            SENT, ORDER,
        ),
        INVOICE, _maybe(UNBLOCK), PAID,
    )),
)


def read_groups(path: Path) -> dict[tuple[str, str], Counter[Trace]]:
    """I percorsi di ogni tipo di acquisto e di documento, con tutti i casi e tutti i passi."""
    groups: dict[tuple[str, str], Counter[Trace]] = defaultdict(Counter)
    events: list[tuple[str, int, str]] = []
    for _, element in iterparse(path):  # noqa: S314 - il dataset pubblico, non un file di un cliente
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in {"event", "trace"}:
            continue
        values = {child.get("key"): child.get("value") or "" for child in element}
        if tag == "event":
            events.append((values["time:timestamp"], len(events), values["concept:name"]))
        else:
            groups[values["Item Category"], values["Document Type"]][tuple(name for *_, name in sorted(events))] += 1
            events = []
        element.clear()
    return groups


def measure(block: Block, variants: Counter[Trace]) -> dict[str, float]:
    unknown = block.steps() - {step for trace in variants for step in trace}
    if unknown:
        raise SystemExit(f"Passi che il log non ha: {sorted(unknown)}")
    return {
        "balance": balance(block, variants), "fitness": trace_fitness(block, variants),
        "precision": Paths(block).precision(variants), "steps": len(block.steps()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", type=Path)
    parser.add_argument("--group", type=int, choices=range(len(WINNER)))
    parser.add_argument("--detail", choices=("essential", "balanced", "detailed"), default="balanced")
    args = parser.parse_args()
    groups = read_groups(args.log)
    for at, (name, parts, published, theirs) in enumerate(WINNER):
        if args.group is not None and args.group != at:
            continue
        variants = sum((groups[part] for part in parts), Counter())
        start = perf_counter()
        ours = _drawn(variants, args.detail)
        seconds = round(perf_counter() - start, 1)
        result = {"gruppo": name, "casi": variants.total(), "pubblicata": published, "dettaglio": args.detail, "secondi": seconds}
        print(json.dumps({**result, "vincitore": measure(theirs, variants), "delir": measure(ours, variants)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
