"""Il calcolo indipendente di consegne, fatture e pagamenti: non usa il codice di DeliR.

    python -m scripts.documents_reference <categorie.csv>

Legge il file grande preparato da `benchmark_bpic2019.py scale`, conta gli esiti da
solo e li confronta con la funzione che risponde alle schermate.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "vpt" / "bench-bpic2019"
#: Passo, e passo che lo annulla.
KINDS = (
    ("Record Goods Receipt", "Cancel Goods Receipt"),
    ("Record Invoice Receipt", "Cancel Invoice Receipt"),
    ("Clear Invoice", None),
)
Event = tuple[str, str, float]


def outcomes(events: list[Event], kinds: tuple[tuple[str, str | None], ...]) -> dict[str, int]:
    """Gli esiti senza un numero di documento. Eventi: caso, passo, momento in secondi, nell'ordine del file."""
    by_case: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for case, step, moment in events:
        by_case[case].append((moment, step))
    moments = sorted(moment for _, _, moment in events)
    end = moments[int((len(moments) - 1) * 0.999)]

    alive: dict[str, list[list[float]]] = {}
    voided: dict[str, list[int]] = {}
    for case, steps in by_case.items():
        steps.sort(key=lambda item: item[0])
        alive[case], voided[case] = [], []
        for name, cancel in kinds:
            open_ones: list[float] = []
            gone = 0
            for moment, step in steps:
                if step == name:
                    open_ones.append(moment)
                elif step == cancel and open_ones:
                    open_ones.pop()
                    gone += 1
            alive[case].append(open_ones)
            voided[case].append(gone)

    found: dict[str, int] = defaultdict(int)
    for left, right in pairwise(range(len(kinds))):
        gaps = [
            b - a for case in alive
            if len(alive[case][left]) == len(alive[case][right])
            for a, b in zip(alive[case][left], alive[case][right], strict=True)
        ]
        ahead = sorted(gap for gap in gaps if gap >= 0)
        late = 0.0
        if ahead:
            place = (len(ahead) - 1) * 0.9
            below = ahead[int(place)]
            late = below + (ahead[min(int(place) + 1, len(ahead) - 1)] - below) * (place - int(place))
        found[f"{left}.early"] = sum(gap < 0 for gap in gaps)
        for case in alive:
            one, other = alive[case][left], alive[case][right]
            if not one and not other:
                continue
            if one and not other and not voided[case][right]:
                waiting = sum(moment + late > end for moment in one)
                for name, number in (("recent", waiting), ("no_second", len(one) - waiting)):
                    if number:
                        found[f"{left}.{name}.cases"] += 1
                        found[f"{left}.{name}.firsts"] += number
                continue
            if not other:
                name = "second_cancelled"
            elif not one:
                name = "first_cancelled" if voided[case][left] else "no_first"
            elif len(one) == len(other):
                name = "only" if len(one) == 1 else "order"
            else:
                # Se gli annullati bastano a pareggiare i conti, la differenza la spiegano loro.
                short = right if len(one) > len(other) else left
                explained = voided[case][short] >= abs(len(one) - len(other))
                names = ("second_cancelled", "more_first") if short == right else ("first_cancelled", "more_second")
                name = names[0] if explained else names[1]
            found[f"{left}.{name}.cases"] += 1
            found[f"{left}.{name}.firsts"] += len(one)
            found[f"{left}.{name}.seconds"] += len(other)
    return {key: number for key, number in found.items() if number}


def delir(path: Path) -> dict[str, int]:
    from backend.eventlog import questions, workbench
    from backend.eventlog.mapping import ColumnMapping, TimestampFormat

    payload = path.read_bytes()
    mapping = ColumnMapping(
        case_id=("ID ordine",), activity=("Attività",), end="Data ora", resource="Utente",
        timestamps=TimestampFormat(timezone="UTC"), merge_repeated=True,
    )
    file = workbench.LogFile(path.name, "", len(payload), ",", lambda: payload)
    report = workbench.run(file, mapping, questions.match_documents)
    workbench.close()
    return flat(report)


def flat(report) -> dict[str, int]:
    """La risposta di DeliR con le stesse chiavi del calcolo indipendente."""
    found: dict[str, int] = {}
    for position, pair in enumerate(report.pairs):
        found[f"{position}.early"] = pair.early
        for item in pair.outcomes:
            found |= {
                f"{position}.{item.outcome}.cases": item.cases,
                f"{position}.{item.outcome}.firsts": item.firsts,
                f"{position}.{item.outcome}.seconds": item.seconds,
            }
    return {key: number for key, number in found.items() if number}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", type=Path)
    path = parser.parse_args().log
    with path.open(encoding="utf-8", newline="") as handle:
        # Le copie si contano una volta: stesso ordine, passo, momento e persona.
        rows = dict.fromkeys((row[0], row[1], row[2], row[3]) for row in list(csv.reader(handle))[1:])
    want = outcomes([(case, step, datetime.fromisoformat(moment).timestamp()) for case, step, moment, _ in rows], KINDS)
    got = delir(path)
    checks = [{"check": key, "delir": got.get(key, 0), "independent": want.get(key, 0)} for key in sorted(want | got)]
    same = sum(check["delir"] == check["independent"] for check in checks)
    print(f"{same} valori su {len(checks)} coincidono")
    for check in checks:
        if check["delir"] != check["independent"]:
            print(check)
    result = {"checks": len(checks), "same": same, "rows": checks}
    (OUT / "documents-whole.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if same == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
