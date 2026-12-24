"""Il calcolo indipendente dei passaggi fra processi: non usa il codice di DeliR.

    python -m scripts.links_reference <categorie.csv> [--files <cartella>]

Dal file grande preparato da `benchmark_bpic2019.py scale` ricava quattro file, uno per
ufficio, ognuno con i soli passi di quell'ufficio e un nome suo per il numero dell'ordine:
quello che un'azienda darebbe esportandoli da sistemi diversi. Conta i passaggi da solo e
li confronta con quelli della mappa. I quattro file vengono dalla stessa azienda ma da un
file solo: provano il calcolo su dati veri, non un'azienda intera.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from itertools import combinations
from pathlib import Path
from statistics import fmean, median

OUT = Path(__file__).resolve().parents[1] / "docs" / "vpt" / "bench-bpic2019"
HEADER = ("Attività", "Data ora", "Utente", "Fornitore")
OFFICES: dict[str, tuple[str, frozenset[str]]] = {
    "Richieste": ("Posizione ordine", frozenset({"Create Purchase Requisition Item", "Release Purchase Requisition"})),
    "Magazzino": ("Rif. ordine", frozenset({"Record Goods Receipt", "Cancel Goods Receipt", "Record Service Entry Sheet"})),
    "Contabilità": ("Ordine fornitore", frozenset({
        "Record Invoice Receipt", "Cancel Invoice Receipt", "Clear Invoice", "Remove Payment Block", "Set Payment Block",
        "Record Subsequent Invoice", "Cancel Subsequent Invoice",
    })),
    "Acquisti": ("ID ordine", frozenset()),  # tutti gli altri passi dell'ufficio acquisti
}
#: Li registra il fornitore, non un ufficio dell'azienda.
OUTSIDE = frozenset({"Vendor creates invoice", "Vendor creates debit memo"})
Row = tuple[str, str, str, str, str]


def by_office(path: Path) -> dict[str, list[Row]]:
    office = {step: name for name, (_, steps) in OFFICES.items() for step in steps}
    files: dict[str, list[Row]] = {name: [] for name in OFFICES}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["Attività"] not in OUTSIDE:
                files[office.get(row["Attività"], "Acquisti")].append(
                    (row["ID ordine"], row["Attività"], row["Data ora"], row["Utente"], row["Fornitore"])
                )
    return files


def passages(one: list[Row], other: list[Row]) -> tuple[bool, dict[str, float]]:
    """Chi viene prima, e i conti. Qui ogni ordine e' un caso solo in ognuno dei due file."""
    def spans(rows: list[Row]) -> dict[str, tuple[float, float]]:
        found: dict[str, tuple[float, float]] = {}
        for order, _, moment, *_ in rows:
            at = datetime.fromisoformat(moment).timestamp()
            first, last = found.get(order, (at, at))
            found[order] = min(first, at), max(last, at)
        return found

    a, b = spans(one), spans(other)
    both = a.keys() & b.keys()
    turned = sum(b[order] < a[order] for order in both) > sum(a[order] < b[order] for order in both)
    if turned:
        a, b = b, a
    waits = [b[order][0] - a[order][1] for order in both if b[order][0] >= max(a[order])]
    return turned, {
        "in comune": len(both),
        "solo prima": len(a) - len(both),
        "solo dopo": len(b) - len(both),
        "a processo finito": len(waits),
        "in anticipo": sum(b[order][0] < a[order][0] for order in both),
        "attesa tipica": round(median(waits), 3) if waits else 0,
        "attesa media": round(fmean(waits), 3) if waits else 0,
    }


def delir(files: dict[str, bytes]) -> tuple[dict[tuple[str, str], dict[str, float]], dict[str, float]]:
    from backend.eventlog.links import find_link, read_codes
    from backend.eventlog.mapping import ColumnMapping, apply_mapping
    from backend.eventlog.readers import read_table

    codes, seconds = {}, {}
    for name, payload in files.items():
        begun = time.perf_counter()
        table = read_table(f"{name}.csv", payload)
        mapping = ColumnMapping(case_id=(OFFICES[name][0],), activity=("Attività",), end="Data ora", resource="Utente")
        log, _ = apply_mapping(table, mapping)
        read = time.perf_counter()
        codes[name] = read_codes(log, table, mapping)
        seconds[f"{name}: lettura"] = round(read - begun, 1)
        seconds[f"{name}: codici"] = round(time.perf_counter() - read, 1)
    found = {}
    begun = time.perf_counter()
    for one, other in combinations(files, 2):
        joined = find_link(codes[one], codes[other])
        if joined is None:
            continue
        link, swapped = joined
        found[(other, one) if swapped else (one, other)] = {
            "in comune": link.received.linked,
            "solo prima": link.sent.cases - link.sent.linked,
            "solo dopo": link.received.cases - link.received.linked,
            "a processo finito": link.after,
            "in anticipo": link.before,
            "attesa tipica": round(link.wait.typical, 3) if link.wait else 0,
            "attesa media": round(link.wait.average, 3) if link.wait else 0,
        }
    seconds["sei coppie"] = round(time.perf_counter() - begun, 1)
    return found, seconds


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--files", type=Path, help="dove scrivere i quattro file, per caricarli nel prodotto")
    options = parser.parse_args()
    rows = by_office(options.log)
    files: dict[str, bytes] = {}
    for name, found in rows.items():
        lines = [(OFFICES[name][0], *HEADER), *found]
        files[name] = "\n".join(",".join(f'"{value}"' for value in line) for line in lines).encode()
        if options.files:
            options.files.mkdir(parents=True, exist_ok=True)
            (options.files / f"{name}.csv").write_bytes(files[name])

    want: dict[tuple[str, str], dict[str, float]] = {}
    for one, other in combinations(rows, 2):
        turned, counts = passages(rows[one], rows[other])
        want[(other, one) if turned else (one, other)] = counts
    got, seconds = delir(files)
    checks = [
        {"from": start, "to": stop, "check": check, "delir": got.get((start, stop), {}).get(check), "independent": value}
        for (start, stop), counts in want.items() for check, value in counts.items()
    ]
    same = sum(check["delir"] == check["independent"] for check in checks) if want.keys() == got.keys() else 0
    print(f"{same} valori su {len(checks)} coincidono; secondi: {seconds}")
    for check in checks:
        print(check)
    result = {"checks": len(checks), "same": same, "rows": checks}
    (OUT / "process-links.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if same == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
