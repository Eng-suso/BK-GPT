"""Benchmark BPIC 2019, passo 2: cio' che DeliR mostra contro un calcolo indipendente.

`benchmark_bpic2019_screen.mjs` usa il prodotto dalle schermate e salva i valori
come si leggono. Qui gli stessi numeri si ricavano dal CSV con la libreria
standard, senza importare nulla di ``backend``, e si confrontano. La conformita'
non passa da un motore di replay: il disegno ammette due sole sequenze e un caso
e' conforme se e' una di quelle.

    uv run python scripts/benchmark_bpic2019.py scale BPI_Challenge_2019.xes /tmp/scala
    node scripts/benchmark_bpic2019_screen.mjs --demo demo.json --scale /tmp/scala
    uv run python scripts/benchmark_bpic2019.py compare --scale /tmp/scala

``scale`` ricava dal dataset originale (non ridistribuito qui) i file grandi per
la prova di scala. ``compare`` esce con 1 se un valore non coincide.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean, median

from defusedxml import ElementTree

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "datasets" / "bpic2019-demo" / "acquisti-imballaggi.csv"
OUT = ROOT / "docs" / "vpt" / "bench-bpic2019"
CASE, ACTIVITY, MOMENT, USER = "ID ordine", "Attività", "Data ora", "Utente"
ORDER, DELIVERY, ISSUED, BOOKED, PAID = (
    "Crea ordine", "Registra consegna", "Il fornitore emette fattura", "Registra fattura", "Paga fattura",
)
#: Le sole sequenze che `processo-raccontato.bpmn` ammette: consegna ed emissione sono in parallelo.
ALLOWED = {(ORDER, DELIVERY, ISSUED, BOOKED, PAID), (ORDER, ISSUED, DELIVERY, BOOKED, PAID)}
#: Gli ordini mai usati per i parametri della simulazione (`demo_acquisti.py`).
HOLDOUT = datetime(2018, 6, 1, tzinfo=UTC)
MIN_CASES = 10
SCALE = (10_000, 25_000, 50_000, 251_734)

Cases = dict[str, list[tuple[datetime, str]]]


def read_cases(path: Path) -> tuple[Cases, int, int]:
    """Casi con gli eventi in ordine di tempo (a pari ora, nell'ordine del file), righe lette e righe identiche tolte."""
    cases: Cases = defaultdict(list)
    seen: set[tuple[str, ...]] = set()
    read = 0
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            read += 1
            key = tuple(row.values())
            if key in seen:
                continue
            seen.add(key)
            cases[row[CASE]].append((datetime.fromisoformat(row[MOMENT].replace("Z", "+00:00")), row[ACTIVITY]))
    for events in cases.values():
        events.sort(key=lambda event: event[0])
    return cases, read, read - len(seen)


def seconds_of(events: list[tuple[datetime, str]]) -> float:
    return (events[-1][0] - events[0][0]).total_seconds()


def percentile(values: list[float], share: float) -> float:
    """Interpolazione lineare fra i due valori vicini."""
    ordered = sorted(values)
    place = (len(ordered) - 1) * share
    low = int(place)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (place - low)


def shown(seconds: float) -> str:
    """Una durata come la scrive l'interfaccia, che taglia e non arrotonda: 84 giorni e 43 minuti sono «84g»."""
    whole = round(seconds)
    days, hours, minutes = whole // 86_400, whole % 86_400 // 3_600, whole % 3_600 // 60
    if days:
        return f"{days}g {hours}h" if hours else f"{days}g"
    return f"{hours}h {minutes} min" if hours and minutes else f"{hours}h" if hours else f"{minutes} min"


def quality(path: Path) -> dict[str, str]:
    cases, _, removed = read_cases(path)
    durations = [seconds_of(events) for events in cases.values()]
    return {
        "events": str(sum(len(events) for events in cases.values())), "excluded": str(removed), "cases": str(len(cases)),
        "activities": str(len({name for events in cases.values() for _, name in events})),
        "cycle": shown(fmean(durations)), "p90": shown(percentile(durations, 0.9)),
    }


def expected() -> dict[str, str]:
    cases, _, _ = read_cases(LOG)
    values = {f"quality.{key}": value for key, value in quality(LOG).items()}
    # Il file non ha inizio delle attivita' ne' costi: la risposta giusta e' dirlo.
    values |= {"quality.waiting": "Non misurabile", "quality.processing": "Non misurabile", "quality.cost": "Non nel log"}

    fitting = sum(tuple(name for _, name in events) in ALLOWED for events in cases.values())
    values["conformance.sentence"] = f"{fitting} casi su {len(cases)} seguono il disegno ({round(100 * fitting / len(cases))}%)."

    drawn = {ORDER, DELIVERY, ISSUED, BOOKED, PAID}
    concluded = [(seconds_of(events), {name for _, name in events}) for events in cases.values() if any(name == PAID for _, name in events)]
    for step in sorted({name for events in cases.values() for _, name in events} - drawn):
        having = [duration for duration, names in concluded if step in names]
        lacking = [duration for duration, names in concluded if step not in names]
        if min(len(having), len(lacking)) >= MIN_CASES:
            values[f"impact.{step}.with"] = f"{shown(median(having))} su {len(having)} casi"
            values[f"impact.{step}.without"] = f"{shown(median(lacking))} su {len(lacking)} casi"

    later = [seconds_of(events) for events in cases.values() if events[0][0] >= HOLDOUT]
    values["holdout.mean.real"] = shown(fmean(later))
    values["holdout.p90.real"] = shown(percentile(later, 0.9))
    return values


def observed(screen: dict) -> dict[str, str]:
    values = {f"quality.{key}": value for key, value in screen["quality"].items()}
    values["conformance.sentence"] = screen["conformance"]["sentence"]
    for step, (having, lacking) in screen["conformance"]["impacts"].items():
        name = step.split("\n")[0]
        values[f"impact.{name}.with"], values[f"impact.{name}.without"] = having, lacking
    if "holdout" in screen:
        values["holdout.mean.real"] = screen["holdout"]["Durata media di un caso"][0]
        values["holdout.p90.real"] = screen["holdout"]["9 casi su 10 si chiudono entro"][0]
    return values


def scale_files(source: Path, target: Path) -> None:
    """I primi N ordini del dataset, con le colonne che servono all'analisi e l'importo che distingue due righe."""
    target.mkdir(parents=True, exist_ok=True)
    handles = {size: (target / f"{size}.csv").open("w", encoding="utf-8", newline="") for size in SCALE}
    writers = {size: csv.writer(handle, lineterminator="\n") for size, handle in handles.items()}
    for writer in writers.values():
        writer.writerow([CASE, ACTIVITY, MOMENT, USER, "Valore EUR"])
    index = 0
    for _, trace in ElementTree.iterparse(source):
        if not trace.tag.endswith("trace"):
            continue
        case = next(child.get("value") for child in trace if child.get("key") == "concept:name")
        rows = []
        for event in trace:
            if event.tag.endswith("event"):
                values = {child.get("key"): child.get("value") for child in event}
                rows.append([case, *(values.get(key, "") for key in ("concept:name", "time:timestamp", "org:resource", "Cumulative net worth (EUR)"))])
        for size, writer in writers.items():
            if index < size:
                writer.writerows(rows)
        index += 1
        trace.clear()
    for handle in handles.values():
        handle.close()


def compare(out: Path, scale: Path | None) -> int:
    captured = json.loads((out / "screen.json").read_text(encoding="utf-8"))
    screen = captured["screen"]
    if screen.get("scale") and scale is None:
        raise SystemExit("La cattura contiene la prova di scala: indica con --scale la cartella dei file grandi.")
    want, got = expected(), observed(screen)
    if "holdout" not in screen:
        want = {key: value for key, value in want.items() if not key.startswith("holdout.")}
    for size, result in screen.get("scale", {}).items():
        if scale is not None and "quality" in result:
            want |= {f"scale.{size}.{key}": value for key, value in quality(scale / f"{size}.csv").items()}
            got |= {f"scale.{size}.{key}": result["quality"][key] for key in ("events", "excluded", "cases", "activities", "cycle", "p90")}
    rows = [{"check": key, "delir": got.get(key), "independent": want.get(key), "same": got.get(key) == want.get(key)} for key in sorted(want.keys() | got.keys())]
    wrong = [row for row in rows if not row["same"]]
    (out / "results.json").write_text(json.dumps({
        "captured_at": captured["captured_at"], "checks": len(rows), "same": len(rows) - len(wrong), "seconds": captured["seconds"], "scale": screen.get("scale", {}), "rows": rows,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows) - len(wrong)} valori su {len(rows)} coincidono")
    for row in wrong:
        print(f"  {row['check']}: DeliR «{row['delir']}», calcolo indipendente «{row['independent']}»")
    return 1 if wrong else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("scale", help="ricava i file grandi dal dataset originale")
    prepare.add_argument("source", type=Path)
    prepare.add_argument("target", type=Path)
    check = commands.add_parser("compare", help="confronta le schermate con il calcolo indipendente")
    check.add_argument("--out", type=Path, default=OUT)
    check.add_argument("--scale", type=Path, help="la cartella dei file grandi, se provati")
    args = parser.parse_args()
    if args.command == "scale":
        scale_files(args.source, args.target)
        return 0
    return compare(args.out, args.scale)


if __name__ == "__main__":
    sys.exit(main())
