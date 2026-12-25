"""Un log a oggetti riscritto come tabelle di un gestionale, e a parte i legami veri fra le tabelle.

Serve a misurare la scoperta dei legami (OC-M3): il motore riceve solo le tabelle, la verita' resta qui.
Ogni versione toglie un aiuto diverso:

- ``plain``: codici e nomi com'erano;
- ``unnamed``: tabelle e colonne si chiamano t1, c1, c2;
- ``dirty``: lo stesso codice scritto in modi diversi, 3% di codici che non esistono, 1% di righe doppie;
- ``numbers``: ogni tabella conta da 1, con nomi utili;
- ``numbers-unnamed``: ogni tabella conta da 1, senza nomi utili;
- ``lines``: un oggetto che sta dentro un altro si riconosce solo da due colonne, il padre e il numero di riga.

    PYTHONPATH=. .venv/bin/python scripts/link_truth.py            # misura e confronta con i criteri
    PYTHONPATH=. .venv/bin/python scripts/link_truth.py --write    # riscrive docs/vpt/bench-oc/links.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from backend.eventlog.relations import Relation, SourceTable, discover
from scripts.fetch_datasets import dataset_path, load_manifest

RESULT = Path(__file__).resolve().parents[1] / "docs" / "vpt" / "bench-oc" / "links.json"
Version = Literal["plain", "unnamed", "dirty", "numbers", "numbers-unnamed", "lines"]
#: Il padre delle righe nella versione ``lines``, e un passo in cui un gestionale scrive due codici sulla stessa riga.
LOGS: dict[str, dict[str, Any]] = {
    "ocel-order-management": {"file": "order-management.json", "lines": ("items", "orders"),
                              "together": ("place order", "orders", "products"), "steps": ("pick item", "payment reminder")},
    "ocel-procure-to-pay": {"file": "procure_to_pay.json", "lines": ("goods receipt", "purchase_order"),
                            "together": None, "steps": ("Create Goods Receipt", "Execute Payment")},
}
#: Dove i dati bastano a decidere da soli (criterio 2).
DECIDABLE: tuple[Version, ...] = ("plain", "dirty", "numbers", "lines")
_MISSING, _REPEATED = 0.03, 0.01


@dataclass
class Made:
    """Una tabella e cio' che di vero si sa: la chiave, e per ogni legame a quale riga porta ogni cella."""

    name: str
    header: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    key: tuple[str, ...] = ()
    #: Colonne -> (tabella, oggetto vero di ogni riga; vuoto se il codice non esiste).
    links: dict[tuple[str, ...], tuple[str, list[str]]] = field(default_factory=dict)
    #: L'oggetto vero di ogni riga.
    own: list[str] = field(default_factory=list)
    repeated: int = 0


def tables(log: dict[str, Any], recipe: dict[str, Any], version: Version) -> list[Made]:
    kind = {one["id"]: one["type"] for one in log["objects"]}
    by_type: dict[str, list[dict]] = defaultdict(list)
    for one in log["objects"]:
        by_type[one["type"]].append(one)
    one_way: dict[tuple[str, str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for one in log["objects"]:
        for link in one.get("relationships", []):
            if (target := kind.get(link["objectId"])) is not None:
                one_way[one["type"], target, link["qualifier"]][one["id"]].add(link["objectId"])
    # La colonna sta dalla parte che ha un solo oggetto dall'altra.
    references: dict[str, list[tuple[str, str, dict[str, str]]]] = defaultdict(list)
    for (source, target, role), pairs in one_way.items():
        if max(map(len, pairs.values())) == 1:
            references[source].append((target, role, {here: next(iter(there)) for here, there in pairs.items()}))
        else:
            references[target].append((source, role, {one: here for here, there in pairs.items() for one in there}))

    codes = _codes(by_type, version)
    line, parent = recipe["lines"]
    lines: dict[str, tuple[str, str]] = {}
    above: dict[str, str] = {}
    if version == "lines":
        above = next(found for target, _, found in references[line] if target == parent)
        count: Counter[str] = Counter()
        for one in by_type[line]:
            owner = above.get(one["id"], "")
            count[owner] += 1
            lines[one["id"]] = (codes.get(owner, "0"), str(count[owner]))

    def reference(made: Made, target: str, role: str, found: list[str]) -> None:
        """Le colonne che portano a ``target``, una riga per volta."""
        if version == "lines" and target == line:
            columns = _unique(made, _singular(parent)), _unique(made, "line")
            made.links[columns] = target, found
            made.links[columns[:1]] = parent, [above.get(one, "") for one in found]
            for row, one in zip(made.rows, found, strict=True):
                row.extend(lines.get(one, ("", "")))
            return
        twice = sum(other == target for other, _, _ in references[made.name]) > 1
        made.links[(_unique(made, f"{_singular(target)} {role}" if twice else f"{_singular(target)} id"),)] = target, found
        for row, one in zip(made.rows, found, strict=True):
            row.append(codes.get(one, ""))

    result = []
    for name, objects in by_type.items():
        made = Made(name, own=[one["id"] for one in objects])
        attributes = list(dict.fromkeys(value["name"] for one in objects for value in one.get("attributes", [])))
        if version == "lines" and name == line:
            made.key = _unique(made, _singular(parent)), _unique(made, "line")
            made.rows = [list(lines[one["id"]]) for one in objects]
            made.links[made.key[:1]] = parent, [above.get(one["id"], "") for one in objects]
        else:
            made.key = (_unique(made, f"{_singular(name)} id"),)
            made.rows = [[codes[one["id"]]] for one in objects]
        for target, role, found in references[name]:
            if version == "lines" and (name, target) == (line, parent):
                continue
            reference(made, target, role, [found.get(one["id"], "") for one in objects])
        made.header += attributes
        for row, one in zip(made.rows, objects, strict=True):
            first = {value["name"]: value["value"] for value in reversed(one.get("attributes", []))}
            row.extend(str(first.get(attribute, "")) for attribute in attributes)
        result.append(made)

    if recipe["together"] is not None:
        step, one_kind, other_kind = recipe["together"]
        pairs = [
            (first["objectId"], second["objectId"]) for event in log["events"] if event["type"] == step
            for first in event["relationships"] if kind[first["objectId"]] == one_kind
            for second in event["relationships"] if kind[second["objectId"]] == other_kind
        ]
        made = Made(f"{one_kind} {other_kind}", rows=[[] for _ in pairs], own=[""] * len(pairs))
        reference(made, one_kind, "", [first for first, _ in pairs])
        reference(made, other_kind, "", [second for _, second in pairs])
        result.append(made)
    for step in recipe["steps"]:
        events = [event for event in log["events"] if event["type"] == step]
        made = Made(step, rows=[[] for _ in events], own=[""] * len(events))
        for target in by_type:
            found = [[link["objectId"] for link in event["relationships"] if kind[link["objectId"]] == target] for event in events]
            if any(found) and max(map(len, found)) == 1:
                reference(made, target, "", [one[0] if one else "" for one in found])
        made.header.append("date")
        for row, event in zip(made.rows, events, strict=True):
            row.append(event["time"])
        result.append(made)

    if version == "dirty":
        _soil(result)
    if version in ("unnamed", "numbers-unnamed"):
        _without_names(result)
    return result


def _codes(by_type: dict[str, list[dict]], version: Version) -> dict[str, str]:
    if version.startswith("numbers"):
        # Mescolati: la prima riga di una tabella non riguarda la prima dell'altra.
        return {
            one["id"]: str(number) for name, objects in by_type.items()
            for number, one in enumerate(random.Random(name).sample(objects, len(objects)), start=1)
        }
    # «goods receipt:1287»: il tipo davanti direbbe da solo a chi si riferisce, e un gestionale non lo scrive.
    return {one["id"]: one["id"].split(":")[1] if ":" in one["id"] else one["id"] for objects in by_type.values() for one in objects}


def _soil(made: list[Made]) -> None:
    chance = random.Random(3)
    for table in made:
        for columns, (_, found) in table.links.items():
            at = table.header.index(columns[0])
            for number, row in enumerate(table.rows):
                if not row[at]:
                    continue
                if chance.random() < _MISSING:
                    row[at], found[number] = f"X{chance.randrange(10**7, 10**8)}", ""
                else:
                    row[at] = chance.choice((str, str.upper, lambda code: f" {code} ", lambda code: f"00{code}" if code.isdigit() else code))(row[at])
        if table.key:
            for number in chance.sample(range(len(table.rows)), int(len(table.rows) * _REPEATED)):
                table.rows.append(list(table.rows[number]))
                table.own.append(table.own[number])
                table.repeated += 1
                for _, found in table.links.values():
                    found.append(found[number])


def _without_names(made: list[Made]) -> None:
    names = {table.name: f"t{number}" for number, table in enumerate(made, start=1)}
    for table in made:
        renamed = {name: f"c{number}" for number, name in enumerate(table.header, start=1)}
        table.name = names[table.name]
        table.header = list(renamed.values())
        table.key = tuple(renamed[name] for name in table.key)
        table.links = {tuple(renamed[one] for one in columns): (names[target], found) for columns, (target, found) in table.links.items()}


def _unique(made: Made, name: str) -> str:
    found, number = name.strip(), 2
    while found in made.header:
        found, number = f"{name} {number}", number + 1
    made.header.append(found)
    return found


def _singular(name: str) -> str:
    return name.removesuffix("s")


# --------------------------------------------------------------------------- #
# La misura
# --------------------------------------------------------------------------- #


def measure(made: list[Made]) -> dict[str, Any]:
    """Le proposte del motore accanto alla verita', legame per legame e riga per riga."""
    found = discover([SourceTable(one.name, tuple(one.header), tuple(map(tuple, one.rows))) for one in made])
    truth = {(one.name, columns, target) for one in made for columns, (target, _) in one.links.items()}
    certain = {(made[r.table].name, r.columns, made[r.target].name) for r in found.relations if r.certain}
    offered = {(made[r.table].name, r.columns, made[r.target].name) for r in found.relations}
    # Due tabelle con la stessa colonna in comune si collegano anche passando dalla prima: vero, ma non e' la verita' scritta.
    right = certain & truth
    pairs = {one: sum(map(bool, one_table.links[one[1]][1])) for one_table in made for one in truth if one[0] == one_table.name}
    total, linked = sum(pairs.values()), sum(pairs[one] for one in right)
    wrong = sum(r.rows for r in found.relations if r.certain and (made[r.table].name, r.columns, made[r.target].name) not in truth)
    precision = linked / (linked + wrong) if linked + wrong else 1.0
    recall = linked / total
    keys = {one.name: one.key for one in made}
    said = {made[number].name: key.columns for number, key in enumerate(found.keys) if key is not None}
    return {
        "links": len(truth), "certain": len(certain), "certain_wrong": sorted(map(str, certain - truth)),
        "not_certain": sorted(map(str, truth - certain)), "not_offered": sorted(map(str, truth - offered)),
        "associations": total, "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(2 * precision * recall / (precision + recall), 4) if linked else 0.0,
        "offered": round(sum(pairs[one] for one in truth & offered) / total, 4),
        "keys_wrong": sorted(f"{name}: {said.get(name)}, vera {key}" for name, key in keys.items() if said.get(name, ()) != key),
        "counts_wrong": _wrong_counts(made, found.relations, found.keys),
    }


def _wrong_counts(made: list[Made], relations: tuple[Relation, ...], keys: tuple[Any, ...]) -> list[str]:
    """Codici mancanti, doppioni e cardinalita' dei legami giusti, contati sulla verita'."""
    wrong = []
    for number, table in enumerate(made):
        key = keys[number]
        if key is not None and key.columns == table.key and key.repeated != table.repeated:
            wrong.append(f"{table.name}: {key.repeated} righe ripetute, vere {table.repeated}")
    for one in relations:
        table = made[one.table]
        if not one.certain or one.columns not in table.links or table.links[one.columns][0] != made[one.target].name:
            continue
        real = table.links[one.columns][1]
        at = table.header.index(one.columns[0])
        missing = sum(bool(row[at].strip()) and not found for row, found in zip(table.rows, real, strict=True))
        # Righe senza un oggetto loro: ognuna vale per se'.
        rows = {(own or f"riga {position}", found) for position, (own, found) in enumerate(zip(table.own, real, strict=True)) if found}
        many = max(Counter(found for _, found in rows).values()) > 1
        if (one.missing_rows, one.many) != (missing, many):
            wrong.append(f"{table.name} {one.columns}: mancano {one.missing_rows} (veri {missing}), molti {one.many} (vero {many})")
    return wrong


def failures(results: dict[str, dict[str, dict[str, Any]]]) -> list[str]:
    """I criteri di ``CORE-OC-ROADMAP.md`` che un risultato non rispetta."""
    found = []
    for log, versions in results.items():
        for version, one in versions.items():
            if one["certain_wrong"]:
                found.append(f"{log} {version}: dati per certi e sbagliati {one['certain_wrong']}")
            if version in DECIDABLE and one["f1"] < 0.95:
                found.append(f"{log} {version}: F1 {one['f1']}")
            if one["offered"] < 0.95:
                found.append(f"{log} {version}: il legame vero e' fra le scelte solo nel {one['offered']:.0%}")
            if one["counts_wrong"]:
                found.append(f"{log} {version}: conteggi {one['counts_wrong']}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true")
    arguments = parser.parse_args()
    manifest = load_manifest()
    results: dict[str, dict[str, dict[str, Any]]] = {}
    for name, recipe in LOGS.items():
        place = dataset_path(manifest[name])
        log = json.loads((place / recipe["file"]).read_text(encoding="utf-8"))
        results[name] = {version: measure(tables(log, recipe, version)) for version in get_args(Version)}
        for version, one in results[name].items():
            print(f"{name:24} {version:16} legami {one['certain']}/{one['links']} F1 {one['f1']:.3f} fra le scelte {one['offered']:.3f}"
                  f" chiavi sbagliate {one['keys_wrong']}")
    if arguments.write:
        RESULT.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for problem in (found := failures(results)):
        print("NO ", problem)
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main())
