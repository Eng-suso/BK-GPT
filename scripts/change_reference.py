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
import json
import os
import random
import re
import sys
import time
import zipfile
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from statistics import fmean
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.eventlog.changes import Changes, changes  # noqa: E402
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=("known", "still", "shuffled", "one"))
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args()
    result = {"known": known, "still": still, "shuffled": shuffled, "one": one}[options.what](options.archive)
    print(result)
    if options.write:
        saved = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {}
        RESULT.write_text(json.dumps(saved | {options.what: result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
