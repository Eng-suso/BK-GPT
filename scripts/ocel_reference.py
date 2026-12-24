"""Quanto contiene un log a oggetti e quanto se ne perde leggendolo un caso alla volta.

Conta direttamente nel file, senza motori di DeliR: sono i numeri che l'importazione a oggetti deve
ritrovare. Per ogni tipo di oggetto dice anche che cosa succede scegliendolo come caso unico:

- ``left_out``: eventi che non riguardano nessun oggetto di quel tipo e spariscono;
- ``copied``: eventi che ne riguardano piu' di uno e diventano piu' righe (``copies`` righe in piu');
- ``mixed_cases``: casi in cui la stessa attivita' torna in piu' eventi su oggetti diversi di un
  altro tipo: l'ordine dei passi mescola storie separate.

    uv run --no-project --with ijson python scripts/ocel_reference.py measure ocel-order-management order-management.json
    uv run --no-project --with ijson python scripts/ocel_reference.py measure --all     # riscrive il file dei numeri

I file di BPI Challenge superano i 2 GB: gli eventi si leggono uno alla volta.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.fetch_datasets import dataset_path, load_manifest  # noqa: E402

RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "ocel-reference.json"
LOGS = (
    ("ocel-order-management", "order-management.json"),
    ("ocel-procure-to-pay", "procure_to_pay.json"),
    ("bpic-ocel2", "BPIC17_ocel2.json"),
    ("bpic-ocel2", "BPIC19_ocel2.json"),
    ("bpic2027-modeler", "modeler/release/full/modeler.ocel.sqlite"),
)


class Object(NamedTuple):
    id: str
    type: str
    #: Righe di valori degli attributi, e quanti attributi hanno valori diversi nel tempo.
    values: int
    changed: int
    links: list[tuple[str, str]]


class Event(NamedTuple):
    id: str
    type: str
    links: list[tuple[str, str]]


def _json_objects(path: Path) -> Iterator[Object]:
    import ijson

    with path.open("rb") as file:
        for one in ijson.items(file, "objects.item", use_float=True):
            names: dict[str, set[str]] = defaultdict(set)
            for value in one.get("attributes") or ():
                names[value["name"]].add(str(value["value"]))
            values = len(one.get("attributes") or ())
            yield Object(one["id"], one["type"], values, sum(len(found) > 1 for found in names.values()), _links(one))


def _json_events(path: Path) -> Iterator[Event]:
    import ijson

    with path.open("rb") as file:
        for one in ijson.items(file, "events.item", use_float=True):
            yield Event(one["id"], one["type"], _links(one))


def _links(one: dict[str, Any]) -> list[tuple[str, str]]:
    return [(link["objectId"], link.get("qualifier") or "") for link in one.get("relationships") or ()]


def _sqlite(base: sqlite3.Connection) -> dict[str, Any]:

    def grouped(query: str) -> dict[str, list[tuple[str, str]]]:
        found: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for source, target, qualifier in base.execute(query):
            found[source].append((target, qualifier))
        return found

    relations = grouped("SELECT ocel_source_id, ocel_target_id, ocel_qualifier FROM object_object")
    touched = grouped("SELECT ocel_event_id, ocel_object_id, ocel_qualifier FROM event_object")
    values, changed = Counter[str](), Counter[str]()
    for (name,) in base.execute("SELECT ocel_type_map FROM object_map_type").fetchall():
        rows = base.execute(f'SELECT * FROM "object_{name}"')  # noqa: S608 - nomi dichiarati nel file stesso
        columns = [column[0] for column in rows.description]
        own = [i for i, column in enumerate(columns) if column not in ("ocel_id", "ocel_time", "ocel_changed_field")]
        different: dict[tuple[str, int], set[str]] = defaultdict(set)
        identity, field = columns.index("ocel_id"), columns.index("ocel_changed_field")
        for row in rows:
            for i in own:
                if row[i] is not None and row[field] in (None, "", columns[i]):
                    values[row[identity]] += 1
                    different[row[identity], i].add(str(row[i]))
        for (owner, _), found in different.items():
            changed[owner] += len(found) > 1
    objects = (Object(i, kind, values[i], changed[i], relations.pop(i, [])) for i, kind in base.execute("SELECT ocel_id, ocel_type FROM object"))
    events = (Event(i, kind, touched.pop(i, [])) for i, kind in base.execute("SELECT ocel_id, ocel_type FROM event"))
    found = count(objects, events)
    # Presi tutti quelli dichiarati, restano i legami che partono da un evento o da un oggetto che non c'e'.
    found["totals"]["object_relations_from_nowhere"] = sum(map(len, relations.values()))
    found["totals"]["event_relations_from_nowhere"] = sum(map(len, touched.values()))
    return found


def measure(path: Path) -> dict[str, Any]:
    if path.suffix != ".sqlite":
        return count(_json_objects(path), _json_events(path))
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as base:
        return _sqlite(base)


def count(objects: Iterable[Object], events: Iterable[Event]) -> dict[str, Any]:
    type_of: dict[str, str] = {}
    relations: list[tuple[str, str, str]] = []
    totals: Counter[str] = Counter()
    per_type: Counter[str] = Counter()
    for one in objects:
        totals["repeated_object_ids"] += one.id in type_of
        type_of[one.id] = one.type
        per_type[one.type] += 1
        totals["object_values"] += one.values
        totals["changing_object_attributes"] += one.changed
        relations += [(one.id, target, qualifier) for target, qualifier in one.links]
    totals["objects"], totals["object_relations"] = len(type_of), len(relations)
    totals["object_relations_to_nowhere"] = sum(target not in type_of for _, target, _ in relations)
    totals["repeated_object_relations"] = len(relations) - len(set(relations))

    event_types: Counter[str] = Counter()
    qualifiers: Counter[str] = Counter()
    seen: set[str] = set()
    used: set[str] = set()
    present: Counter[str] = Counter()
    copied: Counter[str] = Counter()
    copies: Counter[str] = Counter()
    # Per caso, attivita' e altro tipo: gli oggetti del primo evento; diverso da quelli del secondo, il caso e' misto.
    first: dict[tuple[str, str, str, str], frozenset[str]] = {}
    mixed: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for event in events:
        totals["repeated_event_ids"] += event.id in seen
        seen.add(event.id)
        event_types[event.type] += 1
        totals["event_relations"] += len(event.links)
        totals["repeated_event_relations"] += len(event.links) - len(set(event.links))
        by_type: dict[str, set[str]] = defaultdict(set)
        for target, qualifier in event.links:
            if target not in type_of:
                totals["event_relations_to_nowhere"] += 1
                continue
            qualifiers[f"{type_of[target]}: {qualifier or '(senza ruolo)'}"] += 1
            by_type[type_of[target]].add(target)
            used.add(target)
        totals["events_without_objects"] += not by_type
        for kind, ids in by_type.items():
            present[kind] += 1
            copied[kind] += len(ids) > 1
            copies[kind] += len(ids) - 1
            for other, others in by_type.items():
                if other == kind:
                    continue
                same = frozenset(others)
                for i in ids:
                    if first.setdefault((kind, i, event.type, other), same) != same:
                        mixed[kind][other].add(i)
    totals["events"] = event_types.total()
    totals["objects_without_events"] = len(type_of.keys() - used)
    return {
        "totals": dict(sorted(totals.items())),
        "event_types": len(event_types),
        "objects_per_type": dict(per_type.most_common()),
        "roles": dict(qualifiers.most_common()),
        "as_one_case": {
            kind: {
                "left_out": totals["events"] - present[kind], "copied": copied[kind], "copies": copies[kind],
                "mixed_cases": {other: len(cases) for other, cases in sorted(mixed[kind].items())},
            } for kind in per_type
        },
        "cardinalities": _cardinalities(relations, type_of),
    }


def _cardinalities(relations: list[tuple[str, str, str]], type_of: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Le relazioni scritte nel file fra oggetti: quante per lato, per tipo e ruolo."""
    out: dict[tuple[str, str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    back: dict[tuple[str, str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for source, target, qualifier in relations:
        if target in type_of:
            key = (type_of[source], qualifier, type_of[target])
            out[key][source].add(target)
            back[key][target].add(source)
    found = {}
    for key in sorted(out, key=lambda key: -sum(map(len, out[key].values()))):
        right, left = max(map(len, out[key].values())), max(map(len, back[key].values()))
        found[" -> ".join((key[0], key[1] or "(senza ruolo)", key[2]))] = {
            "pairs": sum(map(len, out[key].values())), "most_targets": right, "most_sources": left,
            "observed": f"{'1' if left == 1 else 'N'}:{'1' if right == 1 else 'M' if left > 1 else 'N'}",
        }
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    measuring = commands.add_parser("measure")
    measuring.add_argument("dataset", nargs="?")
    measuring.add_argument("file", nargs="?")
    measuring.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if not args.all and not (args.dataset and args.file):
        parser.error("indica il dataset e il file, oppure --all")
    manifest = load_manifest()
    found = {}
    for dataset, file in LOGS if args.all else ((args.dataset, args.file),):
        found[f"{dataset}/{file}"] = measure(dataset_path(manifest[dataset]) / file)
        print(f"{dataset}/{file}: {found[f'{dataset}/{file}']['totals']}", file=sys.stderr)
    text = json.dumps(found, indent=1, ensure_ascii=False)
    if args.all:
        RESULT.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
