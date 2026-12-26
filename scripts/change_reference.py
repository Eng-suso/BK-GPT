"""I cambiamenti trovati nel processo, misurati su log di cui si sa la risposta.

``known``: i 72 log con nove cambiamenti ciascuno usati da Maaradji e altri (4TU, arXiv 2005.04016), letti dallo zip.
``still``: log che non cambiano. ``one``: log generati con un cambiamento solo, di cui si sa che cosa e'.

    .venv/bin/python -m scripts.change_reference known <DATA.zip> [--write]
    .venv/bin/python -m scripts.change_reference still <DATA.zip> [--write]
    .venv/bin/python -m scripts.change_reference one [--write]

Risultati in ``docs/vpt/bench-oc/changes.json``: solo conteggi.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import re
import sqlite3
import sys
import time
import zipfile
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from statistics import fmean, median
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.eventlog.changes import Changes, changes, compare_periods  # noqa: E402
from backend.eventlog.formats import TimestampFormat  # noqa: E402
from backend.eventlog.mapping import ColumnMapping, apply_mapping  # noqa: E402
from backend.eventlog.linked import ACTIVITY, TIMESTAMP  # noqa: E402
from backend.eventlog.readers import read_table  # noqa: E402
from backend.eventlog.workbench import Prepared  # noqa: E402

RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "changes.json"
PERFORMANCE = RESULT.with_name("performance.json")
#: Un caso: il codice e i suoi eventi (attivita', secondi), in ordine.
Case = tuple[str, list[tuple[str, float]]]
MAPPING = {"case_id": ["Caso"], "activity": ["Attività"], "end": "Fine", "timestamps": {"timezone": "UTC"}}
#: Fra l'inizio di un caso e il successivo, quando si rimettono in fila.
MINUTES = 240
_BEGAN = datetime(2024, 1, 1, tzinfo=UTC).timestamp()
_EVENT = re.compile(rb"<WorkflowModelElement>([^<]*)<.*?<EventType>([^<]*)<.*?<Timestamp>([^<]*)<", re.S)


def read_mxml(archive: Path, name: str) -> list[Case]:
    """I casi nell'ordine del file, con la sola fine di ogni attivita'."""
    with zipfile.ZipFile(archive) as source:
        content = source.read(name)
    cases = []
    for part in content.split(b"<ProcessInstance ")[1:]:
        code = part[part.index(b'id="') + 4:]
        done = [
            (activity.decode(), datetime.fromisoformat(when.decode()).timestamp())
            for activity, kind, when in _EVENT.findall(part) if kind == b"complete"
        ]
        cases.append((code[:code.index(b'"')].decode(), sorted(done, key=lambda one: one[1])))
    return cases


def true_changes(cases: Sequence[Case]) -> list[int]:
    """Dove cambia il modello che ha prodotto i casi: lo dice l'inizio del loro codice (``cb1_61``)."""
    lengths = [len(list(group)) for _, group in groupby(code.split("_")[0] if "_" in code else "" for code, _ in cases)]
    found = [0]
    for length in lengths[:-1]:
        found.append(found[-1] + length)
    return found[1:]


def spaced(cases: Sequence[Case]) -> list[Case]:
    """Gli stessi casi, uno ogni ``MINUTES``: nello zip i pezzi sono incollati con secoli in mezzo, o uno sopra l'altro."""
    return [
        (f"c{number:06d}", [(activity, _BEGAN + number * MINUTES * 60 + when - events[0][1]) for activity, when in events])
        for number, (_, events) in enumerate(cases)
    ]


def prepare(cases: Sequence[Case]) -> Prepared:
    rows = ["Caso;Attività;Fine"]
    for code, events in cases:
        rows += [f"{code};{activity};{datetime.fromtimestamp(when, UTC):%Y-%m-%d %H:%M:%S}" for activity, when in events]
    mapping = ColumnMapping.model_validate(MAPPING)
    table = read_table("log.csv", "\n".join(rows).encode())
    return Prepared(table, mapping, *apply_mapping(table, mapping))


def places(found: Changes) -> list[int]:
    """Il numero del primo caso dopo ogni cambiamento, dalla sua data."""
    return [round((one.at.timestamp() - _BEGAN) / (MINUTES * 60)) for one in found.changes]


def matched(found: Sequence[int], true: Sequence[int], near: float) -> list[int]:
    """Quanto dista ogni cambiamento trovato dal suo, un vero per ogni trovato."""
    left, distances = list(true), []
    for place in found:
        closest = min(left, key=lambda one: abs(one - place), default=None)
        if closest is not None and abs(closest - place) <= near:
            distances.append(abs(closest - place))
            left.remove(closest)
    return distances


def one_known(job: tuple[Path, str]) -> dict[str, Any]:
    cases = read_mxml(*job)
    true, prepared = true_changes(cases), prepare(spaced(cases))
    began = time.monotonic()
    answer = changes(prepared, closed_by=())
    seconds = time.monotonic() - began
    found = places(answer)
    good = matched(found, true, len(cases) * 0.025)
    return {
        "log": Path(job[1]).stem, "cases": len(cases), "true": len(true), "found": len(found), "right": len(good),
        "f": 2 * len(good) / (len(true) + len(found)), "distance": round(fmean(good), 1) if good else None, "seconds": round(seconds, 1), "left_out": answer.cut_at_start + answer.recent,
    }


def names(archive: Path) -> list[str]:
    return sorted(name for name in zipfile.ZipFile(archive).namelist() if name.lower().endswith(".mxml"))


def every(work: Callable[[Any], Any], jobs: Sequence[Any]) -> list[Any]:
    with ProcessPoolExecutor(3) as pool:
        return list(pool.map(work, jobs))


def known(archive: Path) -> dict[str, Any]:
    rows = every(one_known, [(archive, name) for name in sorted(names(archive), key=lambda name: "10k" not in name)])
    for row in rows:
        if row["f"] < 0.9:
            print(row)
    distances = [row["distance"] for row in rows if row["distance"] is not None]
    return {
        "logs": len(rows), "f": round(fmean(row["f"] for row in rows), 3), "distance": round(fmean(distances), 1),
        "false": sum(row["found"] - row["right"] for row in rows), "slowest": max(row["seconds"] for row in rows),
        "below": {row["log"]: round(row["f"], 2) for row in rows if row["f"] < 0.9},
    }


# --------------------------------------------------------------------------- #
# Log che non cambiano, e log con un cambiamento solo
# --------------------------------------------------------------------------- #

_DAY = 86_400.0
#: Quanti casi arrivano ogni giorno della settimana, da lunedi'.
WEEK = (1.3, 1.2, 1.0, 1.0, 1.2, 0.3, 0.1)


def arrivals(draw: random.Random, count: int, days: float, *, growth: float = 1.0, weekly: bool = True) -> list[float]:
    """Inizi in ``days`` giorni: meno nel fine settimana, e alla fine ``growth`` volte quelli dell'inizio."""
    found = []
    highest = max(WEEK) * max(1.0, growth)
    while len(found) < count:
        at = draw.random() * days
        weight = (1 + (growth - 1) * at / days) * (WEEK[int(at) % 7] if weekly else 1.0)
        if draw.random() * highest < weight:
            found.append(_BEGAN + at * _DAY)
    return sorted(found)


def one_still(job: tuple[Path, str, int]) -> int:
    """Casi di un modello solo, in ordine casuale, con le trappole di un'estrazione vera."""
    archive, name, seed = job
    draw = random.Random(seed)
    cases = read_mxml(archive, name)
    edges = [0, *true_changes(cases), len(cases)]
    same = [cases[at] for part in range(seed % 2, len(edges) - 1, 2) for at in range(edges[part], edges[part + 1])]
    draw.shuffle(same)
    days = draw.choice((60, 180, 400))
    starts = arrivals(draw, len(same), days, growth=draw.choice((1.0, 3.0)))
    cut = seed % 3 != 0
    kept: list[Case] = []
    for number, (start, (_, events)) in enumerate(zip(starts, same, strict=True)):
        # Nel fine settimana si lavora piu' piano: ogni settimana uguale, quindi non e' un cambiamento.
        slower = 2.0 if int((start - _BEGAN) / _DAY) % 7 >= 5 else 1.0
        moved = [(activity, start + (when - events[0][1]) * slower) for activity, when in events]
        if cut:
            # L'estrazione prende gli eventi fra due date: ai bordi i casi restano a meta'.
            moved = [one for one in moved if _BEGAN + days * 0.1 * _DAY <= one[1] <= _BEGAN + days * 0.9 * _DAY]
        if moved:
            kept.append((f"c{number:06d}", moved))
    return len(changes(prepare(kept)).changes)


def still(archive: Path) -> dict[str, Any]:
    small = [name for name in names(archive) if "2.5k" in name or re.search(r"[a-zA-Z]5k", name)]
    jobs = [(archive, name, number * 10 + turn) for number, name in enumerate(small) for turn in range(6)]
    alarms = every(one_still, jobs)
    return {"logs": len(alarms), "with_alarm": sum(count > 0 for count in alarms), "share": round(sum(count > 0 for count in alarms) / len(alarms), 4)}


def real_lives(name: str) -> list[Case]:
    """Gli oggetti di un log pubblico con i loro eventi, dal tipo che qui si guarda."""
    from backend.eventlog.object_rules import Views
    from scripts.fetch_datasets import dataset_path, load_manifest

    item = next(one for one in json.loads(PERFORMANCE.read_text(encoding="utf-8"))["logs"] if one["name"] == name)
    path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
    table, mapping = read_table(path.name, path.read_bytes()), ColumnMapping.model_validate(item["mapping"])
    view = Views(Prepared(table, mapping, *apply_mapping(table, mapping)), (), {}).of(item["types"][0])
    assert view is not None
    return [(code, [(event.activity, event.end.timestamp()) for event in events]) for code, events in view.cases.items()]


def one_shuffled(job: tuple[str, int]) -> tuple[str, int]:
    """Un log vero con ogni oggetto spostato all'inizio di un altro, scelto a caso: nessun periodo e' piu' speciale."""
    name, seed = job
    cases = real_lives(name)
    starts = [events[0][1] for _, events in cases]
    random.Random(seed).shuffle(starts)
    moved = [(code, [(activity, start + when - events[0][1]) for activity, when in events]) for start, (code, events) in zip(starts, cases, strict=True)]
    return name, len(changes(prepare(moved)).changes)


def shuffled(_: Path) -> dict[str, Any]:
    rows = every(one_shuffled, [(name, seed) for seed in range(30) for name in ("order-management", "procure-to-pay", "camunda-modeler")])
    return {name: {"logs": 30, "with_alarm": sum(count > 0 for one, count in rows if one == name)} for name in dict.fromkeys(name for name, _ in rows)}


KINDS = ("activity_added", "activity_removed", "activity_moved", "slower", "faster", "more_linked")


def generated(seed: int, kind: str | None, count: int = 1500) -> tuple[Prepared, datetime]:
    """Un ordine con i suoi articoli: a un certo giorno cambia una cosa sola."""
    draw = random.Random(seed)
    starts = arrivals(draw, count, 240)
    turn = starts[int(count * draw.uniform(0.3, 0.7))]
    objects: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for number, start in enumerate(starts):
        new = kind is not None and start >= turn
        steps = ["Ordina", "Controlla", "Prepara", "Spedisci", "Incassa"]
        if kind == "activity_removed" and new or kind != "activity_removed" and draw.random() < 0.3:
            steps.remove("Controlla")
        if kind == "activity_added" and new and draw.random() < 0.6:
            steps.insert(3, "Collauda")
        if kind == "activity_moved" and new:
            steps[-2:] = ["Incassa", "Spedisci"]
        items = 1 + (draw.random() < 0.4) + (draw.random() < 0.2) + (1 if kind == "more_linked" and new else 0)
        codes = [f"o{number:05d}", *(f"a{number:05d}-{one}" for one in range(items))]
        objects += [{"id": code, "type": "Ordine" if code[0] == "o" else "Articolo"} for code in codes]
        when = start
        for step in steps:
            if step != "Ordina":
                speed = {"slower": 1.8, "faster": 0.5}.get(kind or "", 1.0) if new and step == "Prepara" else 1.0
                when += draw.lognormvariate(0, 0.6) * 0.8 * _DAY * speed
            events.append({
                "id": f"e{len(events)}", "type": step, "time": f"{datetime.fromtimestamp(when, UTC):%Y-%m-%dT%H:%M:%SZ}", "attributes": [],
                "relationships": [{"objectId": code, "qualifier": ""} for code in codes],
            })
    file = {
        "objectTypes": [{"name": name, "attributes": []} for name in ("Ordine", "Articolo")],
        "eventTypes": [{"name": name, "attributes": []} for name in sorted({event["type"] for event in events})],
        "objects": objects, "events": events,
    }
    table = read_table("log.json", json.dumps(file).encode())
    mapping = ColumnMapping(case_id=("Ordine",), activity=(ACTIVITY,), timestamp=TIMESTAMP, timestamps=TimestampFormat(timezone="UTC"))
    return Prepared(table, mapping, *apply_mapping(table, mapping)), datetime.fromtimestamp(turn, UTC)


def names_it(kind: str, first: Any) -> bool:
    """Se la prima differenza e' quella messa nel log."""
    sign = first.sign
    around = {sign.name, sign.then}
    return {
        "activity_added": "Collauda" in around, "activity_removed": "Controlla" in around, "activity_moved": sign.kind == "step" and bool(around & {"Spedisci", "Incassa"}),
        "slower": sign.kind == "wait" and sign.name == "Prepara" and first.after > first.before,
        "faster": sign.kind == "wait" and sign.name == "Prepara" and first.after < first.before,
        "more_linked": sign.kind == "linked" and first.after > first.before,
    }[kind]


def one_planted(job: tuple[int, str | None]) -> tuple[str | None, int, bool, bool, float]:
    seed, kind = job
    prepared, turn = generated(seed, kind)
    found = changes(prepared).changes
    near = [one for one in found if abs((one.at - turn).total_seconds()) <= 6 * _DAY]
    distance = abs((near[0].at - turn).total_seconds()) / _DAY if near else 0.0
    return kind, len(found), bool(near), bool(near) and kind is not None and names_it(kind, near[0].differences[0]), distance


def one(_: Path) -> dict[str, Any]:
    rows = every(one_planted, [(seed, kind) for kind in (*KINDS, None) for seed in range(40)])
    result: dict[str, Any] = {}
    for kind in KINDS:
        mine = [row for row in rows if row[0] == kind]
        result[kind] = {
            "logs": len(mine), "found": sum(row[2] for row in mine), "named": sum(row[3] for row in mine),
            "extra": sum(row[1] - row[2] for row in mine), "days_away": round(fmean([row[4] for row in mine if row[2]] or [0.0]), 1),
        }
    still_ones = [row for row in rows if row[0] is None]
    return result | {"none": {"logs": len(still_ones), "with_alarm": sum(row[1] > 0 for row in still_ones)}}


# --------------------------------------------------------------------------- #
# Due periodi, e gli stessi numeri in SQL
# --------------------------------------------------------------------------- #

SIGNS = """
WITH seen AS (
  SELECT *, MIN(end) OVER (PARTITION BY object) AS begin FROM event
), told AS (
  SELECT *, LAG(activity) OVER w AS previous, MAX(end) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS ready
  FROM seen WHERE end <= begin + :watched WINDOW w AS (PARTITION BY object ORDER BY end, id)
), chosen AS (
  SELECT DISTINCT object, CASE WHEN date(begin, 'unixepoch') BETWEEN :a AND :b THEN 1 ELSE 2 END AS part FROM told
  WHERE date(begin, 'unixepoch') BETWEEN :a AND :b OR date(begin, 'unixepoch') BETWEEN :c AND :d
)
"""
SHARES = SIGNS + """
SELECT 'activity', activity, '', part, COUNT(DISTINCT object) FROM told JOIN chosen USING (object) GROUP BY activity, part
UNION ALL SELECT 'step', COALESCE(previous, ''), activity, part, COUNT(DISTINCT object) FROM told JOIN chosen USING (object) GROUP BY previous, activity, part
UNION ALL SELECT 'repeat', activity, '', part, COUNT(*) FROM (SELECT activity, part, object FROM told JOIN chosen USING (object) GROUP BY activity, part, object HAVING COUNT(*) > 1)
  GROUP BY activity, part
UNION ALL SELECT '', '', '', part, COUNT(*) FROM chosen GROUP BY part
"""
WAITS = SIGNS + """
SELECT activity, part, end - ready FROM (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY object, activity ORDER BY end, id) AS turn FROM told WHERE ready IS NOT NULL
) JOIN chosen USING (object) WHERE turn = 1
"""


def again(cases: Sequence[Case], days: tuple[Any, ...], watched: float) -> dict[tuple[str, str, str], tuple[float | None, float | None]]:
    """Quote e mediane dei due periodi, da SQLite."""
    base = sqlite3.connect(":memory:")
    base.execute("CREATE TABLE event (id INTEGER PRIMARY KEY, object TEXT, activity TEXT, end REAL)")
    base.executemany("INSERT INTO event (object, activity, end) VALUES (?, ?, ?)", [
        # Il file ha i secondi: il conto parte dagli stessi istanti.
        (code, activity, float(int(when))) for code, events in cases for activity, when in events
    ])
    values = dict(zip("abcd", (day.isoformat() for day in days), strict=True)) | {"watched": watched}
    counts: dict[tuple[str, str, str], dict[int, float]] = defaultdict(dict)
    for kind, name, then, part, count in base.execute(SHARES, values):
        counts[kind, name, then][part] = count
    whole = counts.pop(("", "", ""))
    found = {key: (both.get(1, 0) / whole[1], both.get(2, 0) / whole[2]) for key, both in counts.items()}
    waits: dict[str, dict[int, list[float]]] = defaultdict(lambda: {1: [], 2: []})
    for name, part, wait in base.execute(WAITS, values):
        waits[name][part].append(wait)
    return found | {("wait", name, ""): tuple(median(one) if one else None for one in both.values()) for name, both in waits.items()}  # type: ignore[misc]


def one_period(job: tuple[int, str | None]) -> tuple[str | None, int, bool, int, int]:
    """Prima e dopo una data. Quante differenze sostenute, se la prima e' quella vera, numeri confrontati e diversi."""
    seed, kind = job
    prepared, turn = generated(seed, kind)
    log, _, _ = prepared.mapped()
    begins = sorted(events[0].end.date() for events in log.cases().values())
    day = turn.date() - timedelta(days=1)
    days = (begins[0], day, day + timedelta(days=2), begins[-1])
    answer = compare_periods(prepared, first=days[:2], second=days[2:])  # type: ignore[arg-type]
    real = [one for one in answer.differences if one.supported]
    cases = [(code, [(event.activity, event.end.timestamp()) for event in events]) for code, events in log.cases().items()]
    last = datetime.fromtimestamp(max(event.end.timestamp() for event in log.events) - answer.watched, UTC).date() - timedelta(days=1)
    # Chi e' iniziato da poco non si confronta: il secondo conto si ferma un giorno intero prima.
    checked = compare_periods(prepared, first=days[:2], second=(days[2], last))
    theirs = again(cases, (*days[:3], last), checked.watched)
    pairs = [(one, theirs[one.sign.kind, one.sign.name, one.sign.then]) for one in checked.differences if one.sign.kind not in ("duration", "linked")]
    wrong = sum(
        any((a is None) != (b is None) or (a is not None and b is not None and abs(a - b) > 1e-6 * max(1.0, abs(a))) for a, b in zip((one.before, one.after), other, strict=True))
        for one, other in pairs
    )
    return kind, len(real), bool(real) and kind is not None and names_it(kind, real[0]), len(pairs), wrong


def periods(_: Path) -> dict[str, Any]:
    rows = every(one_period, [(seed, None) for seed in range(200)] + [(seed, kind) for kind in KINDS for seed in range(20)])
    same = [row for row in rows if row[0] is None]
    return {
        "same": {"comparisons": len(same), "with_difference": sum(row[1] > 0 for row in same)},
        "changed": {"comparisons": len(rows) - len(same), "named": sum(row[2] for row in rows)},
        "numbers": sum(row[3] for row in rows), "different": sum(row[4] for row in rows),
    }


# --------------------------------------------------------------------------- #
# Chi esegue, in SQL
# --------------------------------------------------------------------------- #

#: Gli eventi del file con i valori di chi ha lavorato (``who``, in ordine, separati da «|») e il loro tipo.
WORK = """
CREATE TABLE work AS SELECT e.id, e.activity, e.end, w.who, CASE WHEN w.who IS NULL THEN 'nobody' WHEN w.kinds > 1 OR w.kind IS NULL THEN 'unknown' ELSE w.kind END AS kind
FROM event e LEFT JOIN (
  SELECT event, GROUP_CONCAT(value, '|') AS who, COUNT(DISTINCT COALESCE(kind, '?')) AS kinds, MIN(kind) AS kind
  FROM (SELECT DISTINCT d.event, d.value, k.kind FROM done d LEFT JOIN kinds k USING (value) ORDER BY d.event, d.value) GROUP BY event
) w ON w.event=e.id;
"""
PASSED = """
WITH line AS (
  SELECT w.id, w.kind, w.who, w.end, LAG(w.id) OVER turn AS before,
         MAX(w.end) OVER (turn ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS ready
  FROM touch t JOIN work w ON w.id=t.event WINDOW turn AS (PARTITION BY t.object ORDER BY w.end, w.id)
)
SELECT b.kind, l.kind, l.end - l.ready FROM line l JOIN work b ON b.id=l.before WHERE b.who IS NOT NULL AND l.who IS NOT NULL AND b.who<>l.who
GROUP BY b.id, l.id
"""

#: L'attesa di ogni evento una volta: con piu' oggetti, dall'ultimo pronto.
WAITED = """
WITH line AS (
  SELECT w.id, w.kind, w.end - MAX(w.end) OVER (PARTITION BY t.object ORDER BY w.end, w.id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS wait
  FROM touch t JOIN work w ON w.id=t.event
)
SELECT kind, MIN(wait) FROM line WHERE wait IS NOT NULL GROUP BY id
"""


def _by_modeler(base: sqlite3.Connection, path: Path) -> None:
    """Camunda Modeler, dalle tabelle del suo file: gli utenti di ogni evento e il loro tipo."""
    base.execute("ATTACH DATABASE ? AS source", (f"{path.as_uri()}?mode=ro",))
    tables = base.execute("SELECT ocel_type, ocel_type_map FROM source.event_map_type").fetchall()
    base.execute("CREATE TEMP TABLE told (code TEXT, activity TEXT, end REAL)")
    for name, table in tables:
        base.execute(f'INSERT INTO told SELECT ocel_id, ?, unixepoch(ocel_time) FROM source."event_{table}"', (name,))  # noqa: S608 - nomi del dataset verificato
    base.execute("INSERT INTO event SELECT e.rowid, t.activity, t.end FROM source.event e JOIN told t ON t.code=e.ocel_id")
    base.execute("CREATE TEMP TABLE number AS SELECT ocel_id AS code, rowid AS id FROM source.event")
    base.execute("CREATE INDEX temp.by_code ON number (code)")
    base.execute("INSERT INTO touch SELECT DISTINCT n.id, r.ocel_object_id FROM source.event_object r JOIN number n ON n.code=r.ocel_event_id JOIN source.object o ON o.ocel_id=r.ocel_object_id WHERE o.ocel_type='pull_request'")
    base.execute("INSERT INTO done SELECT DISTINCT n.id, u.type FROM source.event_object r JOIN number n ON n.code=r.ocel_event_id JOIN source.object_user u ON u.ocel_id=r.ocel_object_id WHERE u.type<>''")


def _by_xes(base: sqlite3.Connection, path: Path) -> None:
    from xml.etree.ElementTree import iterparse

    number = 0
    with gzip.open(path) as source:
        code, held = "", []
        for _, node in iterparse(source):  # noqa: S314 - dataset pubblico con impronta verificata
            tag = node.tag.rpartition("}")[2]
            if tag == "event":
                held.append({one.get("key"): one.get("value") for one in node})
                node.clear()
            elif tag == "trace":
                code = next(one.get("value") for one in node if one.get("key") == "concept:name")
                for one in held:
                    number += 1
                    base.execute("INSERT INTO event VALUES (?, ?, ?)", (number, one["concept:name"], datetime.fromisoformat(one["time:timestamp"]).timestamp()))
                    base.execute("INSERT INTO touch VALUES (?, ?)", (number, code))
                    if one.get("org:resource"):
                        base.execute("INSERT INTO done VALUES (?, ?)", (number, one["org:resource"]))
                held = []
                node.clear()


def _numbers(rows: Any) -> dict[tuple[Any, ...], int]:
    return {tuple(key): count for *key, count in rows}


def performers_again(_: Path) -> dict[str, Any]:
    from backend.eventlog.performers import Performers, performers
    from scripts.fetch_datasets import dataset_path, load_manifest

    config: dict[str, tuple[str | None, dict[str, Any], Callable[[sqlite3.Connection, Path], None]]] = {
        "camunda-modeler": ("user · type", {"User": "person", "Bot": "bot"}, _by_modeler),
        # Tipi messi qui solo per provare il conto: il log non dice chi e' un bot.
        "bpic2017": (None, {"User_1": "bot", "User_2": "person", "User_3": "person"}, _by_xes),
    }
    found = {}
    for name, (column, kinds, fill) in config.items():
        item = next(one for one in json.loads(PERFORMANCE.read_text(encoding="utf-8"))["logs"] if one["name"] == name)
        path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
        base = sqlite3.connect("file::memory:", uri=True)
        base.executescript("CREATE TABLE event (id INTEGER PRIMARY KEY, activity TEXT, end REAL); CREATE TABLE touch (event INT, object TEXT); CREATE TABLE done (event INT, value TEXT); CREATE TABLE kinds (value TEXT, kind TEXT);")
        fill(base, path)
        base.executemany("INSERT INTO kinds VALUES (?, ?)", kinds.items())
        base.executescript(WORK)
        content = path.read_bytes()
        table = read_table(path.name.removesuffix(".gz"), gzip.decompress(content) if path.suffix == ".gz" else content)
        mapping = ColumnMapping.model_validate(item["mapping"])
        prepared = Prepared(table, mapping, *apply_mapping(table, mapping))
        began = time.monotonic()
        report = performers(prepared, chosen=Performers(column, kinds))
        seconds = time.monotonic() - began
        waits: dict[tuple[str, str], list[float]] = defaultdict(list)
        for before, after, wait in base.execute(PASSED):
            waits[before, after].append(wait)
        mine: dict[Any, Any] = {("kind", one.who): one.events for one in report.kinds}
        theirs: dict[Any, Any] = {("kind", kind): count for (kind,), count in _numbers(base.execute("SELECT kind, COUNT(*) FROM work GROUP BY kind")).items()}
        mine |= {(one.who, activity): count for one in report.kinds for activity, count in one.activities}
        whole = _numbers(base.execute("SELECT kind, activity, COUNT(*) FROM work GROUP BY kind, activity"))
        theirs |= {key: whole.get(key) for key in mine if key[0] != "kind"}
        mine |= {("passed", one.before, one.after): (one.times, round(one.waiting.typical, 3) if one.waiting else None) for one in report.handovers}
        theirs |= {("passed", *key): (len(some), round(median(some), 3)) for key, some in waits.items()}
        ready: dict[str, list[float]] = defaultdict(list)
        for who, wait in base.execute(WAITED):
            ready[who].append(wait)
        mine |= {("waiting", one.who): (one.waiting.cases, round(one.waiting.typical, 3)) for one in report.kinds if one.waiting}
        theirs |= {("waiting", key): (len(some), round(median(some), 3)) for key, some in ready.items()}
        months = _numbers(base.execute("SELECT strftime('%Y-%m-01', end, 'unixepoch'), kind, COUNT(*) FROM work GROUP BY 1, 2"))
        mine |= {("month", one.since.isoformat(), kind): count for one in report.periods for kind, count in one.events.items()}
        theirs |= {("month", *key): count for key, count in months.items()}
        apart = {key: (mine.get(key), theirs.get(key)) for key in mine.keys() | theirs.keys() if mine.get(key) != theirs.get(key)}
        print(name, list(apart.items())[:8])
        found[name] = {"events": report.events, "numbers": len(theirs), "different": len(apart), "whole": sum(one.events for one in report.kinds) == report.events, "seconds": round(seconds, 1)}
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=("known", "still", "shuffled", "one", "periods", "performers"))
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args()
    result = {"known": known, "still": still, "shuffled": shuffled, "one": one, "periods": periods, "performers": performers_again}[options.what](options.archive)
    print(result)
    if options.write:
        saved = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {}
        RESULT.write_text(json.dumps(saved | {options.what: result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
