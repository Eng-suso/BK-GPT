"""I tempi a oggetti calcolati una seconda volta, in SQL, senza i motori di DeliR; e la sincronizzazione secondo ocpa.

``check`` legge gli eventi dal file, li mette in SQLite e rifa' ogni numero: durata, attesa, lavorazione e attesa di altri
oggetti per tipo, sincronizzazione e raccolta per attivita', ore di ogni risorsa, iniziati e conclusi per periodo, ritardi fra oggetti
collegati, SLA. Confronta tutto con DeliR e scrive ``docs/vpt/bench-oc/performance.json``.

    .venv/bin/python -m scripts.performance_reference check --write
    .venv/bin/python -m scripts.performance_reference export ocel-order-management order-management.json /tmp/om orders items packages
    uv run --no-project --python 3.10 --with ocpa==1.3.4 python scripts/performance_reference.py ocpa /tmp/om

ocpa (MIT) e' il programma degli autori di OPerA: gira in un ambiente a parte e non entra nel prodotto.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import fmean, median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "performance.json"

#: Ogni evento nella storia di ogni oggetto, con il momento in cui l'oggetto era pronto. Senza l'inizio l'evento e' la sua fine.
STORY = """
DROP TABLE IF EXISTS story;
CREATE TEMP TABLE story AS
SELECT t.type, t.object, e.id, e.activity, e.start, COALESCE(e.start, e.end) AS begin, e.end,
       MAX(e.end) OVER (PARTITION BY t.type, t.object ORDER BY COALESCE(e.start, e.end), e.end, e.id
                        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS ready
FROM touch t JOIN event e ON e.id=t.event WHERE t.type IN (SELECT value FROM json_each(:types));
"""
LIVES = """
WITH latest AS (SELECT id, MAX(ready) AS ready FROM story GROUP BY id)
SELECT s.type, MAX(s.end) - MIN(s.begin) AS duration,
       SUM(MAX(0, s.begin - COALESCE(s.ready, s.begin))) AS waiting, SUM(s.end - s.begin) AS processing,
       SUM(CASE WHEN s.ready IS NULL THEN 0 ELSE MAX(0, MIN(l.ready, s.begin) - s.ready) END) AS others,
       COUNT(*) = COUNT(s.start) AS timed
FROM story s JOIN latest l ON l.id=s.id GROUP BY s.type, s.object
HAVING SUM(s.activity IN (SELECT json_each.value FROM json_each(json_extract(:closing, '$."' || s.type || '"')))) > 0
"""
MEETINGS = "SELECT activity, MAX(ready) - MIN(ready) FROM story WHERE ready IS NOT NULL GROUP BY id, activity HAVING COUNT(*) > 1"
POOLING = """
SELECT activity, type, MAX(ready) - MIN(ready) FROM story WHERE ready IS NOT NULL AND id IN
  (SELECT id FROM story WHERE ready IS NOT NULL GROUP BY id HAVING COUNT(*) > 1)
GROUP BY id, activity, type HAVING COUNT(*) > 1
"""
LATE = """
WITH part AS (SELECT id, activity, type, MAX(ready) AS ready FROM story WHERE ready IS NOT NULL GROUP BY id, activity, type)
SELECT p.activity, p.type, p.ready - MAX(o.ready) AS late FROM part p JOIN part o ON o.id=p.id AND o.type<>p.type
GROUP BY p.id, p.activity, p.type HAVING late > 0
"""
#: Le ore di ognuno, unendo i lavori che si sovrappongono.
BUSY = """
WITH seen AS (SELECT person, start, end, MAX(end) OVER (PARTITION BY person ORDER BY start, end ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS until
         FROM event WHERE start IS NOT NULL AND person <> '')
SELECT person, SUM(MAX(0, end - MAX(start, COALESCE(until, start)))), SUM(end - start) FROM seen GROUP BY person
"""
PERIODS = """
WITH life AS (SELECT type, object, MIN(begin) AS since, MAX(end) AS until,
    SUM(activity IN (SELECT json_each.value FROM json_each(json_extract(:closing, '$."' || story.type || '"')))) > 0 AS done FROM story GROUP BY type, object)
SELECT type, date(since, 'unixepoch', :floor, :back) AS period, 1, 0 FROM life UNION ALL
SELECT type, date(until, 'unixepoch', :floor, :back), 0, 1 FROM life WHERE done
"""
#: Il giorno, il lunedi' o il primo del mese di un momento.
FLOORS = {
    "day": {"floor": "+0 days", "back": "+0 days"}, "week": {"floor": "weekday 0", "back": "-6 days"}, "month": {"floor": "start of month", "back": "+0 days"},
}
LATE_OBJECTS = """
SELECT object FROM touch t JOIN event e ON e.id=t.event WHERE t.type=:type GROUP BY object
HAVING CASE WHEN SUM(e.activity IN (SELECT value FROM json_each(:steps))) > 0 THEN MAX(e.end) ELSE (SELECT MAX(end) FROM story) END
       - MIN(COALESCE(e.start, e.end)) > :limit
"""
DELAYS = """
WITH a AS (SELECT t.object, MIN(e.end) AS at FROM touch t JOIN event e ON e.id=t.event WHERE t.type=:one AND e.activity=:first GROUP BY t.object),
b AS (SELECT t.object, e.end AS at FROM touch t JOIN event e ON e.id=t.event WHERE t.type=:other AND e.activity=:then)
SELECT a.object, l.b, MIN(CASE WHEN b.at >= a.at THEN b.at - a.at END), COUNT(b.at) FROM a
JOIN link l ON l.a_type=:one AND l.b_type=:other AND l.a=a.object LEFT JOIN b ON b.object=l.b GROUP BY a.object, l.b
"""


def spread(values: Sequence[float]) -> list[float] | None:
    """Quanti, mediana, media e nove su dieci: scritti qui di nuovo, non presi da DeliR."""
    if not values:
        return None
    ordered = sorted(values)
    at = (len(ordered) - 1) * 0.9
    low = int(at)
    high = ordered[min(low + 1, len(ordered) - 1)]
    return [len(ordered), median(ordered), fmean(ordered), ordered[low] + (high - ordered[low]) * (at - low)]


def _grouped(rows: Any) -> dict[str, list[float] | None]:
    found: dict[str, list[float]] = defaultdict(list)
    for *names, value in rows:
        found[" | ".join(names)].append(value)
    return {name: spread(values) for name, values in found.items()}


def _inside(found: Mapping[str, list[int]], first: str, last: str) -> dict[str, list[int]]:
    """La serie nel periodo del log, e quanti oggetti iniziano fuori."""
    kept = {since: counts for since, counts in found.items() if first <= since <= last}
    return kept | {"fuori": [sum(started for since, (started, _) in found.items() if since not in kept)]}


def second_version(base: sqlite3.Connection, types: Sequence[str], closing: Mapping[str, Sequence[str]], step: str, window: tuple[str, str]) -> dict[str, Any]:
    base.executescript(STORY.replace(":types", "'" + json.dumps(list(types)).replace("'", "''") + "'"))
    answers = {"types": json.dumps(list(types)), "closing": json.dumps({name: list(steps) for name, steps in closing.items()})}
    lives: dict[str, dict[str, list[float]]] = {name: {"duration": [], "waiting": [], "processing": [], "others": []} for name in types}
    for name, duration, waiting, processing, others, timed in base.execute(LIVES, answers):
        lives[name]["duration"].append(duration)
        lives[name]["others"].append(others)
        if timed:
            lives[name]["waiting"].append(waiting)
            lives[name]["processing"].append(processing)
    flow: dict[str, dict[str, list[int]]] = {name: defaultdict(lambda: [0, 0]) for name in types}
    for name, period, started, concluded in base.execute(PERIODS, answers | FLOORS[step]):
        flow[name][period][0] += started
        flow[name][period][1] += concluded
    events, touches = base.execute("SELECT COUNT(DISTINCT id), COUNT(*) FROM story").fetchone()
    return {
        "types": {name: {key: spread(values) for key, values in one.items()} for name, one in lives.items()},
        "meetings": _grouped(base.execute(MEETINGS)),
        "pooling": _grouped(base.execute(POOLING)),
        "late": _grouped(base.execute(LATE)),
        "busy": {name: [busy, total - busy] for name, busy, total in base.execute(BUSY)},
        "flow": {name: _inside(found, *window) for name, found in flow.items()},
        "work": [events, touches - events],
    }


def delays_again(base: sqlite3.Connection, *, one: str, first: str, other: str, then: str) -> dict[str, Any]:
    rows = base.execute(DELAYS, {"one": one, "first": first, "other": other, "then": then}).fetchall()
    whole: dict[str, list[float | None]] = defaultdict(list)
    for code, _, seconds, _ in rows:
        whole[code].append(seconds)
    return {
        "pairs": spread([seconds for *_, seconds, _ in rows if seconds is not None]),
        "reversed": sum(seconds is None and seen > 0 for *_, seconds, seen in rows),
        "missing": sum(seconds is None and seen == 0 for *_, seconds, seen in rows),
        "whole": spread([max(filter(lambda one: one is not None, found)) for found in whole.values() if None not in found]),  # type: ignore[type-var]
    }


def late_objects(base: sqlite3.Connection, name: str, steps: Sequence[str], days: float) -> set[str]:
    return {code for (code,) in base.execute(LATE_OBJECTS, {"type": name, "steps": json.dumps(list(steps)), "limit": days * 86_400})}


# --------------------------------------------------------------------------- #
# DeliR nella stessa forma
# --------------------------------------------------------------------------- #


def as_read(one: Any) -> list[float] | None:
    return None if one is None else [one.cases, one.typical, one.average, one.p90]


def window(found: Any) -> tuple[str, str]:
    """Il primo e l'ultimo periodo della serie, uguali per tutti i tipi."""
    periods = next(iter(found.flow.values())).periods
    return periods[0].since.isoformat(), periods[-1].since.isoformat()


def first_version(found: Any) -> dict[str, Any]:
    flow = {
        name: {period.since.isoformat(): [period.started, period.concluded] for period in one.periods if period.started or period.concluded} | {"fuori": [one.outside]}
        for name, one in found.flow.items()
    }
    return {
        "types": {
            one.name: {"duration": as_read(one.duration), "waiting": as_read(one.waiting), "processing": as_read(one.processing), "others": as_read(one.for_others)}
            for one in found.types
        },
        "meetings": {one.activity: as_read(one.synchronization) for one in found.meetings},
        "pooling": {f"{one.activity} | {part.object_type}": as_read(part.pooling) for one in found.meetings for part in one.arrivals if part.pooling},
        "late": {f"{one.activity} | {part.object_type}": as_read(part.delay) for one in found.meetings for part in one.arrivals if part.delay},
        "busy": {one.name: [one.busy, one.overlapping] for one in found.resources if one.busy is not None},
        "flow": flow,
        "work": [found.work.events, found.work.repeated],
    }


def differences(mine: Any, theirs: Any, where: str = "") -> list[str]:
    """Dove i due conti si allontanano di piu' di un millesimo di secondo e di un miliardesimo."""
    if isinstance(mine, dict) and isinstance(theirs, dict):
        return [line for key in sorted(mine.keys() | theirs.keys()) for line in differences(mine.get(key), theirs.get(key), f"{where}/{key}")]
    if isinstance(mine, list) and isinstance(theirs, list) and len(mine) == len(theirs):
        return [line for at, pair in enumerate(zip(mine, theirs, strict=True)) for line in differences(*pair, f"{where}[{at}]")]
    if isinstance(mine, (int, float)) and isinstance(theirs, (int, float)):
        return [] if abs(mine - theirs) <= max(1e-3, abs(theirs) * 1e-9) else [f"{where}: {mine} / {theirs}"]
    return [] if mine == theirs else [f"{where}: {mine} / {theirs}"]


# --------------------------------------------------------------------------- #
# I log veri
# --------------------------------------------------------------------------- #


def _numbers(found: Any) -> int:
    return sum(map(_numbers, found.values() if isinstance(found, dict) else found)) if isinstance(found, (dict, list)) else found is not None


def check(only: Sequence[str], write: bool) -> int:
    sys.path.insert(0, str(ROOT))
    from backend.eventlog.mapping import ColumnMapping, apply_mapping
    from backend.eventlog.object_rules import Views
    from backend.eventlog.performance import delays, performance
    from backend.eventlog.readers import read_table
    from backend.eventlog.rules import Rule
    from backend.eventlog.workbench import Prepared
    from scripts.fetch_datasets import dataset_path, load_manifest
    from scripts.object_rules_reference import database, derive_links, read_ocel, read_xes

    config = json.loads(RESULT.read_text(encoding="utf-8"))
    wrong = 0
    for item in config["logs"]:
        if only and item["name"] not in only:
            continue
        path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
        case = item["mapping"]["case_id"][0]
        log = read_xes(path, case, item["objects"], item["mapping"]["resource"]) if ".xes" in path.name else read_ocel(path)
        # Il file scrive solo la fine; e la persona, se e' un oggetto, e' il primo dei suoi codici.
        log.events = [
            (name, None, end, person or "", touched)  # type: ignore[misc]
            for name, _, end, person, touched in log.events if any(kind in item["types"] for kind, _ in touched)
        ]
        base = database(log)
        content = path.read_bytes()
        table = read_table(path.name.removesuffix(".gz"), gzip.decompress(content) if path.suffix == ".gz" else content)
        del content
        mapping = ColumnMapping.model_validate(item["mapping"])
        prepared = Prepared(table, mapping, *apply_mapping(table, mapping))
        began = time.monotonic()
        found = performance(prepared, types=item["types"])
        seconds = time.monotonic() - began
        closing = {one.name: one.closed_by for one in found.types}
        mine, theirs = first_version(found), second_version(base, item["types"], closing, found.step, window(found))
        for one in item["delays"]:
            name = f"{one['object_type']} «{one['first']}» → {one['linked_type']} «{one['then']}»"
            answer = delays(prepared, **one)
            mine[name] = {"pairs": as_read(answer.pairs), "reversed": answer.reversed, "missing": answer.missing, "whole": as_read(answer.whole)}
            derive_links(base, one["object_type"], one["linked_type"])
            theirs[name] = delays_again(base, one=one["object_type"], first=one["first"], other=one["linked_type"], then=one["then"])
        views, late = Views(prepared, (), {}), {}
        for name, days in item["limits"].items():
            view = views.of(name)
            assert view is not None
            verdicts = view.verdicts(Rule(kind="completed_within", within_days=days))
            late[name] = sorted(code for code, verdict in verdicts if verdict.outcome == "violated")
            different = set(late[name]) ^ late_objects(base, name, closing[name], days)
            mine[f"SLA {name}"], theirs[f"SLA {name}"] = len(different), 0
        apart = differences(mine, theirs)
        wrong += bool(apart)
        item["result"] = {"numbers": _numbers(mine), "different": len(apart), "late": {name: len(codes) for name, codes in late.items()}}
        print(f"{item['name']}: {item['result']} in {seconds:.1f} s", *apart[:12], sep="\n  ", flush=True)
    if write:
        RESULT.write_text(json.dumps(config, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("nessuna differenza" if not wrong else f"{wrong} log con differenze")
    return 1 if wrong else 0


def export(dataset: str, file: str, target: Path, types: Sequence[str]) -> int:
    """Lo stesso log per ocpa, con i soli tipi scelti, e la sincronizzazione e la raccolta di DeliR."""
    sys.path.insert(0, str(ROOT))
    from backend.eventlog.linked import ACTIVITY, TIMESTAMP
    from backend.eventlog.mapping import ColumnMapping, apply_mapping
    from backend.eventlog.performance import performance
    from backend.eventlog.readers import read_table
    from backend.eventlog.workbench import Prepared
    from scripts.fetch_datasets import dataset_path, load_manifest
    from scripts.object_rules_reference import read_ocel

    path = dataset_path(load_manifest()[dataset]) / file
    table = read_table(path.name, path.read_bytes())
    mapping = ColumnMapping(case_id=(types[0],), activity=(ACTIVITY,), timestamp=TIMESTAMP)
    found = first_version(performance(Prepared(table, mapping, *apply_mapping(table, mapping)), types=types))
    target.mkdir(parents=True, exist_ok=True)
    (target / "delir.json").write_text(json.dumps({"types": list(types), "meetings": found["meetings"], "pooling": found["pooling"]}), encoding="utf-8")
    rows = [[name, end, {kind: [code for one, code in touched if one == kind] for kind in types}] for name, _, end, _, touched in read_ocel(path).events]
    (target / "events.json").write_text(json.dumps([row for row in rows if any(row[2].values())]), encoding="utf-8")
    return 0


def against_ocpa(folder: Path) -> int:
    """Per ogni attivita' la somma dei tempi, che nei due conti e' la stessa: ocpa conta zero dove un solo oggetto era in corso."""
    import pandas as pd
    from ocpa.algo.enhancement.event_graph_based_performance import algorithm
    from ocpa.objects.log.importer.csv import factory

    mine = json.loads((folder / "delir.json").read_text())
    rows = json.loads((folder / "events.json").read_text())
    types = mine["types"]
    # Due eventi di un oggetto nello stesso secondo non hanno un ordine scritto: a ocpa si da' quello del file, come in DeliR.
    table = [{"event_id": at, "event_activity": name, "event_timestamp": pd.Timestamp(end, unit="s") + pd.Timedelta(at, unit="us"), **touched} for at, (name, end, touched) in enumerate(rows)]
    source = folder / "events.csv"
    pd.DataFrame(table).to_csv(source, index=False)
    log = factory.apply(file_path=str(source), parameters={
        "obj_names": types, "val_names": [], "act_name": "event_activity", "time_name": "event_timestamp", "sep": ",",
    })
    wrong = 0
    for activity in sorted({name for name, *_ in rows}):
        asked = {"measure": "synchronization", "activity": activity, "aggregation": "avg"}
        events = sum(name == activity for name, *_ in rows)
        theirs = algorithm.apply(log, parameters=asked) * events
        cases, _, average, _ = mine["meetings"].get(activity) or [0, 0, 0, 0]
        same = abs(theirs - cases * average) <= max(1, theirs * 1e-6)
        wrong += not same
        print(f"{activity}: DeliR {cases * average / 86_400:.3f} g, ocpa {theirs / 86_400:.3f} g{'' if same else '  DIVERSO'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check")
    checking.add_argument("only", nargs="*")
    checking.add_argument("--write", action="store_true")
    exporting = commands.add_parser("export")
    exporting.add_argument("dataset")
    exporting.add_argument("file")
    exporting.add_argument("target", type=Path)
    exporting.add_argument("types", nargs="+")
    commands.add_parser("ocpa").add_argument("target", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        sys.exit(check(args.only, args.write))
    sys.exit(export(args.dataset, args.file, args.target, args.types) if args.command == "export" else against_ocpa(args.target))
