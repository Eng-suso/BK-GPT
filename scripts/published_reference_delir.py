"""Le regole pubblicate di uno studio, controllate dal motore di DeliR e messe accanto al calcolo indipendente.

    uv run python -m scripts.published_reference_delir docs/vpt/bench-storico/bpic2019.json BPI_Challenge_2019.xes

`published_reference` segue l'ordine delle righe del file, come gli autori; DeliR non decide
l'ordine di due passi scritti alla stessa ora e li dichiara «non si puo' sapere». Percio' i casi
pubblicati devono stare fra le violazioni di DeliR e le violazioni piu' i «non si puo' sapere».
Esce con 1 se per una regola non e' cosi'.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import read_table
from backend.eventlog.rules import Rule, RuleCondition, check_rules


def rule_of(item: dict, groups: dict) -> Rule:
    first, *also = (
        RuleCondition(column=f"case:{column}", operator=operator, value=value)
        for column, test in groups[item["group"]].items()
        for operator, value in test.items()
    )
    return Rule(kind="before", step=item["step"], other=item["other"], each=item["each"], when=first, also=tuple(also))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    published = {item["id"]: item for item in json.loads(args.config.with_suffix(".result.json").read_text(encoding="utf-8"))["rules"]}

    table = read_table(args.log.name, args.log.read_bytes())
    mapping = ColumnMapping(
        case_id=("case:concept:name",), activity=("concept:name",), end="time:timestamp",
        timestamps=TimestampFormat(timezone="UTC"), keep_identical=True,
    )
    log, quality = apply_mapping(table, mapping)
    print(f"{quality.events} eventi, {len(log.cases())} casi")
    report = check_rules(log, table, mapping, [rule_of(item, config["groups"]) for item in config["rules"]], closed_by=())
    wrong = 0
    for item, result in zip(config["rules"], report.results, strict=True):
        counts, reference = result.counts, published[item["id"]]["all_rows"]
        fits = not result.problem and counts["violated"] <= reference["cases"] <= counts["violated"] + counts["unknown"]
        wrong += not fits
        print(item["id"], "ok" if fits else "DIVERSA", "casi:", reference["cases"], "DeliR:", counts, {
            reason: number for reason, number in result.reasons.items() if number
        }, result.problem or "")
    return int(bool(wrong))


if __name__ == "__main__":
    sys.exit(main())
