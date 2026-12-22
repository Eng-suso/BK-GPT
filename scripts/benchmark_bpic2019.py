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
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from math import isclose, sqrt
from statistics import fmean, median, variance
from zoneinfo import ZoneInfo

from defusedxml import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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
#: I confronti letti a schermo: due tempi fra passi, e il peso di un passo a parita' di fornitore.
BETWEEN = ((DELIVERY, BOOKED), (BOOKED, PAID))
WEIGHED, SUPPLIER = "Sblocca pagamento", "Fornitore"
ROME = ZoneInfo("Europe/Rome")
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


def count(number: int) -> str:
    """Un conteggio come lo scrive l'italiano: i punti delle migliaia da cinque cifre in su."""
    return f"{number:,}".replace(",", ".") if number >= 10_000 else str(number)


def quality(path: Path) -> dict[str, str]:
    cases, _, removed = read_cases(path)
    durations = [seconds_of(events) for events in cases.values()]
    return {
        "events": count(sum(len(events) for events in cases.values())), "excluded": count(removed), "cases": count(len(cases)),
        "activities": str(len({name for events in cases.values() for _, name in events})),
        "cycle": shown(fmean(durations)), "p90": shown(percentile(durations, 0.9)),
    }


def comparisons(cases: Cases) -> dict[str, str]:
    """Tempi fra due passi, ripetizioni, fornitori a confronto e peso dello sblocco a parita' di fornitore."""
    values: dict[str, str] = {}
    for start, end in BETWEEN:
        waits = waits_between(cases, start, end)
        values[f"between.{start} → {end}"] = " | ".join((shown(median(waits)), shown(fmean(waits)), shown(percentile(waits, 0.9)), count(len(waits))))

    repeats = {case: {name: times for name, times in Counter(name for _, name in events).items() if times > 1} for case, events in cases.items()}
    for step in {name for found in repeats.values() for name in found}:
        times = [found[step] for found in repeats.values() if step in found]
        values[f"repeats.{step}"] = f"{len(times)} | {sum(times) - len(times)}"

    concluded, blocked, members = by_supplier(cases)

    def signed(seconds: float) -> str:
        return f"{shown(abs(seconds))} in {'meno' if seconds < 0 else 'più'}"

    for label, (typical, average, margin) in zip(("Tutti i casi", f"A parità di {SUPPLIER}"), gaps(concluded, blocked, members), strict=True):
        values[f"weight.{label}"] = f"{signed(typical)} | {signed(average)} ± {shown(margin)}"

    start, end = BETWEEN[-1]
    for name, inside in members.items():
        if len(inside) < MIN_CASES:
            continue
        waits = waits_between({case: cases[case] for case in inside}, start, end)
        durations = [concluded[case] for case in inside]
        between = f"{shown(median(waits))} media {shown(fmean(waits))}" if len(waits) >= MIN_CASES else "—"
        values[f"group.{name}"] = " | ".join((
            f"{shown(median(durations))} media {shown(fmean(durations))}", between,
            whole_percent(sum(bool(repeats[case]) for case in inside) / len(inside)), whole_percent(sum(case in blocked for case in inside) / len(inside)),
        ))
    return values


def waits_between(cases: Cases, start: str, end: str) -> list[float]:
    """Secondi dal primo ``start`` al primo ``end`` che lo segue, nei casi che li hanno in quest'ordine."""
    waits = []
    for events in cases.values():
        names = [name for _, name in events]
        if start in names and end in names[names.index(start) + 1:]:
            begin = names.index(start)
            waits.append((events[names.index(end, begin + 1)][0] - events[begin][0]).total_seconds())
    return waits


def by_supplier(cases: Cases) -> tuple[dict[str, float], set[str], dict[str, list[str]]]:
    """Durata dei casi pagati, quelli con lo sblocco, e i casi di ogni fornitore."""
    supplier = suppliers()
    concluded = {case: seconds_of(events) for case, events in cases.items() if any(name == PAID for _, name in events)}
    blocked = {case for case in concluded if any(name == WEIGHED for _, name in cases[case])}
    members: dict[str, list[str]] = defaultdict(list)
    for case in concluded:
        members[supplier[case]].append(case)
    return concluded, blocked, members


def gaps(concluded: dict[str, float], blocked: set[str], members: dict[str, list[str]]) -> tuple[tuple[float, float, float], ...]:
    """Quanto durano in piu' i casi con lo sblocco (mediana, media, margine al 95%): su tutti, e a parita' di fornitore."""
    def gap(inside: list[str]) -> tuple[float, float, float, int] | None:
        having = [concluded[case] for case in inside if case in blocked]
        lacking = [concluded[case] for case in inside if case not in blocked]
        if min(len(having), len(lacking)) < MIN_CASES:
            return None
        error = variance(having) / len(having) + variance(lacking) / len(lacking)
        return median(having) - median(lacking), fmean(having) - fmean(lacking), error, len(having)

    whole = gap(list(concluded))
    assert whole is not None
    inside = [found for group in members.values() if (found := gap(group))]
    weight = sum(size for *_, size in inside)
    return (
        (whole[0], whole[1], 1.959964 * sqrt(whole[2])),
        (
            sum(typical * size for typical, _, _, size in inside) / weight,
            sum(average * size for _, average, _, size in inside) / weight,
            1.959964 * sqrt(sum(error * size**2 for *_, error, size in inside)) / weight,
        ),
    )


def exact() -> dict[str, tuple[float, float]]:
    """I numeri di DeliR prima che lo schermo li tagli, accanto a quelli indipendenti.

    Sullo schermo «84g» copre un'ora di differenza: qui si confrontano i secondi. E' l'unico
    punto che usa il codice di DeliR, dalla stessa funzione che risponde alle schermate.
    """
    from backend.eventlog import questions, workbench
    from backend.eventlog.mapping import ColumnMapping, TimestampFormat

    payload = LOG.read_bytes()
    file = workbench.LogFile(LOG.name, "", len(payload), None, lambda: payload)
    mapping = ColumnMapping(
        case_id=(CASE,), activity=(ACTIVITY,), timestamp=MOMENT, resource=USER, timestamps=TimestampFormat(timezone="UTC"),
    )
    cases, _, _ = read_cases(LOG)
    durations = [seconds_of(events) for events in cases.values()]
    summary = workbench.run(file, mapping, questions.analyze, elements=[]).summary
    assert summary is not None
    values = {"cycle.average": (summary["cycle"]["avg"], fmean(durations)), "cycle.p90": (summary["cycle"]["p90"], percentile(durations, 0.9))}
    for start, end in BETWEEN:
        transition = workbench.run(file, mapping, questions.compare, first=start, then=end).transition
        assert transition is not None and transition.spread is not None
        waits = waits_between(cases, start, end)
        spread = transition.spread
        values |= {
            f"between.{start} → {end}.typical": (spread.typical, median(waits)),
            f"between.{start} → {end}.average": (spread.average, fmean(waits)),
            f"between.{start} → {end}.p90": (spread.p90, percentile(waits, 0.9)),
        }
    compared = workbench.run(file, mapping, questions.compare, step=WEIGHED, group_by=SUPPLIER)
    for label, delir, independent in zip(("all", "parity"), (compared.effect, compared.parity), gaps(*by_supplier(cases)), strict=True):
        assert delir is not None
        for name, mine, theirs in zip(("typical", "average", "margin"), (delir.typical, delir.average, delir.average_margin), independent, strict=True):
            values[f"weight.{label}.{name}"] = (mine, theirs)
    return values


def suppliers() -> dict[str, str]:
    with LOG.open(encoding="utf-8", newline="") as handle:
        return {row[CASE]: row[SUPPLIER] for row in csv.DictReader(handle)}


def whole_percent(share: float) -> str:
    """Come `Math.round`: a meta' si sale."""
    return f"{int(share * 100 + 0.5)}%"


def cut(cases: Cases) -> dict[str, str]:
    """I casi senza pagamento fermi a meno di una durata tipica dall'ultima data del file."""
    whole = median(seconds_of(events) for events in cases.values() if {ORDER, PAID} <= {name for _, name in events})
    last = max(events[-1][0] for events in cases.values())
    first = min(events[0][0] for events in cases.values())
    still_open = {
        case for case, events in cases.items()
        if all(name != PAID for _, name in events) and (last - events[-1][0]).total_seconds() < whole
    }
    started = {
        case for case, events in cases.items()
        if all(name != ORDER for _, name in events) and (events[0][0] - first).total_seconds() < whole
    }
    kept = [seconds_of(events) for case, events in cases.items() if case not in still_open | started]
    return {"cut.open": count(len(still_open)), "cut.cases": count(len(kept)), "cut.cycle": shown(fmean(kept))}


def period(path: Path) -> dict[str, str]:
    """I casi con date isolate, il periodo che resta senza e i casi che ci stanno per intero."""
    cases, _, _ = read_cases(path)
    moments = sorted(moment for events in cases.values() for moment, _ in events)
    low, high = moments[int(len(moments) * 0.05)], moments[int(len(moments) * 0.95)]
    margin = max(high - low, timedelta(days=1))
    usual = [moment for moment in moments if low - margin <= moment <= high + margin]
    first, last = usual[0].astimezone(ROME).date(), usual[-1].astimezone(ROME).date()
    far = sum(any(not usual[0] <= moment <= usual[-1] for moment, _ in events) for events in cases.values())
    kept = sum(all(first <= moment.astimezone(ROME).date() <= last for moment, _ in events) for events in cases.values())
    return {"far": count(far), "from": first.isoformat(), "to": last.isoformat(), "kept": count(kept)}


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

    values |= comparisons(cases)
    values |= cut(cases)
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
    for name, prefix in (("between", "between"), ("repeats", "repeats"), ("weight", "weight"), ("groups", "group")):
        values |= {f"{prefix}.{key}": " | ".join(cells) for key, cells in screen["comparisons"][name].items()}
    values |= {f"cut.{key}": value for key, value in screen["cut"].items()}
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
            wanted = period(scale / f"{size}.csv")
            want |= {f"scale.{size}.period.{key}": wanted[key] for key in result["period"]}
            got |= {f"scale.{size}.period.{key}": value for key, value in result["period"].items()}
    if scale is not None and screen.get("runs"):
        size = max(screen["scale"], key=int)
        whole = quality(scale / f"{size}.csv")
        rows_in_file = sum(1 for _ in csv.reader((scale / f"{size}.csv").open(encoding="utf-8", newline=""))) - 1
        for number, run in enumerate(screen["runs"], start=1):
            want |= {f"run.{number}.{key}": value for key, value in whole.items()} | {f"run.{number}.rows": str(rows_in_file)}
            got |= {f"run.{number}.{key}": run["quality"][key] for key in whole}
            # Nessuna riga sparita: quelle usate e quelle escluse, lette sullo schermo, fanno tutto il file.
            got[f"run.{number}.rows"] = str(sum(int(run["quality"][key].replace(".", "")) for key in ("events", "excluded")))
    # Un milionesimo di secondo: l'arrotondamento dei numeri in virgola mobile, non dello schermo.
    for key, (mine, theirs) in exact().items():
        same = isclose(mine, theirs, rel_tol=0, abs_tol=1e-6)
        want[f"exact.{key}"], got[f"exact.{key}"] = f"{theirs:.6f} s", f"{theirs if same else mine:.6f} s"
    rows = [{"check": key, "delir": got.get(key), "independent": want.get(key), "same": got.get(key) == want.get(key)} for key in sorted(want.keys() | got.keys())]
    wrong = [row for row in rows if not row["same"]]
    (out / "results.json").write_text(json.dumps({
        "captured_at": captured["captured_at"], "checks": len(rows), "same": len(rows) - len(wrong), "seconds": captured["seconds"], "scale": screen.get("scale", {}), "runs": screen.get("runs", []), "rows": rows,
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
