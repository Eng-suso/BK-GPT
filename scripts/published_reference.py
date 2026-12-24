"""Riproduce i risultati pubblicati di uno studio su un event log, con un calcolo indipendente da DeliR.

Che cosa controllare sta in un file di configurazione (`docs/vpt/bench-storico/*.json`):
gruppi di casi, regole di precedenza, tempi fra due passi e i valori pubblicati. Qui
non c'e' nessun nome di processo: un altro studio e' un altro file.

    uv run python -m scripts.published_reference docs/vpt/bench-storico/bpic2019.json BPI_Challenge_2019.xes

Ogni numero si calcola due volte: su tutte le righe e togliendo quelle uguali in ogni
attributo, per vedere se quella scelta cambia i risultati. Esce con 1 se una regola,
su tutte le righe, non coincide con quella pubblicata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import fmean, median
from typing import Any, NamedTuple

from defusedxml import ElementTree

DAY = 86_400


class Event(NamedTuple):
    activity: str
    moment: str
    #: Tutti gli attributi: due eventi sono uguali solo se lo sono qui.
    values: tuple[tuple[str, str], ...]

    def seconds(self) -> float:
        return datetime.fromisoformat(self.moment.replace("Z", "+00:00")).timestamp()


class Broken(NamedTuple):
    violations: int
    #: I casi con almeno una violazione, e quelli che la regola riguarda.
    cases: int
    concerned: int

    @property
    def percent(self) -> float:
        return round(100 * self.cases / self.concerned, 2) if self.concerned else 0.0


def unmatched(activities: Sequence[str], step: str, other: str, *, each: bool) -> int | None:
    """Quante volte ``other`` arriva senza uno ``step`` prima; ``None`` se ``other`` non c'e'.

    Con ``each`` ogni ``other`` consuma uno ``step`` precedente suo; senza, basta che uno
    ``step`` venga prima del primo ``other``.
    """
    if other not in activities:
        return None
    available = missing = 0
    for activity in activities:
        if activity == step:
            available += 1
        elif activity == other:
            if not each:
                return int(not available)
            if available:
                available -= 1
            else:
                missing += 1
    return missing


def precedence(cases: Iterable[Sequence[str]], step: str, other: str, *, each: bool) -> Broken:
    found = [missing for case in cases if (missing := unmatched(case, step, other, each=each)) is not None]
    return Broken(sum(found), sum(1 for missing in found if missing), len(found))


def waits(cases: Iterable[Sequence[Event]], starts: Sequence[str], end: str) -> list[float]:
    """Giorni dal primo dei passi ``starts`` al primo ``end`` che non viene prima; un valore per caso."""
    found = []
    for events in cases:
        start = min((event.seconds() for event in events if event.activity in starts), default=None)
        if start is None:
            continue
        after = [moment for event in events if event.activity == end and (moment := event.seconds()) >= start]
        if after:
            found.append((min(after) - start) / DAY)
    return found


def belongs(attributes: dict[str, str], where: dict[str, dict[str, str]]) -> bool:
    return all(
        attributes.get(name, "") == test["is"] if "is" in test else attributes.get(name, "") != test["is_not"]
        for name, test in where.items()
    )


def without_copies(events: Sequence[Event]) -> list[Event]:
    return list(dict.fromkeys(events))


def read(path: Path, groups: dict[str, dict[str, dict[str, str]]]) -> tuple[dict[str, list[list[Event]]], int]:
    """I casi di ogni gruppo, con gli eventi nell'ordine del file, e quanti casi non stanno in un gruppo solo."""
    found: dict[str, list[list[Event]]] = {name: [] for name in groups}
    astray = 0
    for _, trace in ElementTree.iterparse(path):
        if not trace.tag.endswith("trace"):
            continue
        attributes = {child.get("key"): child.get("value") for child in trace if not child.tag.endswith("event")}
        events = []
        for element in trace:
            if element.tag.endswith("event"):
                values = tuple((child.get("key"), sys.intern(child.get("value") or "")) for child in element)
                named = dict(values)
                events.append(Event(named["concept:name"], named["time:timestamp"], values))
        mine = [name for name, where in groups.items() if belongs(attributes, where)]
        astray += len(mine) != 1
        for name in mine:
            found[name].append(events)
        trace.clear()
    return found, astray


def inside(cases: Iterable[Sequence[Event]], since: str, until: str) -> list[Sequence[Event]]:
    """I casi con tutte le date nel periodo, estremi compresi (UTC)."""
    first = datetime.combine(date.fromisoformat(since), datetime.min.time(), UTC).isoformat()[:19]
    last = datetime.combine(date.fromisoformat(until) + timedelta(days=1), datetime.min.time(), UTC).isoformat()[:19]
    return [events for events in cases if all(first <= event.moment[:19] < last for event in events)]


def provenance(source: Path, md5: str) -> dict[str, Any]:
    """Con che cosa e' stato ottenuto il risultato."""
    def git(*words: str) -> str:
        return subprocess.run(["git", *words], capture_output=True, text=True, check=True).stdout.strip()

    return {
        "file": source.name, "md5": md5, "bytes": source.stat().st_size,
        "commit": git("rev-parse", "HEAD"), "uncommitted_changes": bool(git("status", "--porcelain", "--", "scripts", "backend")),
        "python": platform.python_version(), "machine": platform.machine(), "processors": os.cpu_count(),
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def reproduce(config: dict[str, Any], groups: dict[str, list[list[Event]]]) -> dict[str, Any]:
    single = {name: [without_copies(events) for events in cases] for name, cases in groups.items()}
    copies = Counter(
        event.activity
        for cases in groups.values() for events in cases
        for event, times in Counter(events).items() for _ in range(times - 1)
    )
    names = {
        kind: {name: [[event.activity for event in events] for events in cases] for name, cases in data.items()}
        for kind, data in (("all_rows", groups), ("without_copies", single))
    }
    rules = []
    for rule in config["rules"]:
        row = dict(rule)
        for kind, data in names.items():
            broken = precedence(data[rule["group"]], rule["step"], rule["other"], each=rule["each"])
            row[kind] = {**broken._asdict(), "percent": broken.percent}
            row[f"{kind}_same"] = {key: row[kind][key] for key in rule["reported"]} == rule["reported"]
        rules.append(row)
    period = config["period"]
    in_period = {name: inside(cases, **period) for name, cases in single.items()}
    times = []
    for wait in config["waits"]:
        found = waits(in_period[wait["group"]], wait["from"], wait["to"])
        times.append({**wait, "found": {"cases": len(found), "mean": round(fmean(found), 1), "median": round(median(found), 1)}})
    return {
        "groups": {name: len(cases) for name, cases in groups.items()},
        "events": sum(len(events) for cases in groups.values() for events in cases),
        "copies": {"total": copies.total(), "by_activity": dict(copies.most_common())},
        "rules": rules,
        "waits": times,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", type=Path)
    parser.add_argument("log", type=Path)
    arguments = parser.parse_args()
    config = json.loads(arguments.config.read_text(encoding="utf-8"))
    with arguments.log.open("rb") as handle:
        md5 = hashlib.file_digest(handle, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
    if md5 != config["dataset"]["md5"]:
        print(f"Il file non e' quello dello studio: md5 {md5}, atteso {config['dataset']['md5']}")
        return 1
    groups, astray = read(arguments.log, config["groups"])
    result = {"run": provenance(arguments.log, md5), "cases_outside_one_group": astray, **reproduce(config, groups)}
    target = arguments.config.with_suffix(".result.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    whole = sum(result["groups"].values()) == config["dataset"]["cases"] and result["events"] == config["dataset"]["events"] and not astray
    for kind, label in (("all_rows", "tutte le righe"), ("without_copies", "senza le righe uguali")):
        print(f"{label}: {sum(rule[f'{kind}_same'] for rule in result['rules'])} regole su {len(result['rules'])} come pubblicate")
    for wait in result["waits"]:
        print(wait["group"], " + ".join(wait["from"]), "->", wait["to"], "pubblicato", wait["reported"], "trovato", wait["found"])
    if not whole:
        print("Casi o eventi diversi da quelli dello studio.")
    return 0 if whole and all(rule["all_rows_same"] for rule in result["rules"]) else 1


if __name__ == "__main__":
    sys.exit(main())
