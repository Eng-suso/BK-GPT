"""Fitness e precision di PM4Py sulle stesse reti di DeliR: il metro, non una dipendenza.

PM4Py e' AGPL: non entra nel prodotto ne' nel suo ambiente. Gira in un ambiente a
parte, su reti di Petri esportate da DeliR, e qui se ne conservano solo i numeri
(`tests/eventlog/pm4py_reference.json`), con cui si confrontano i test.

    uv run python scripts/pm4py_reference.py export /tmp/reti.json --random 0 60
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 \
        python scripts/pm4py_reference.py measure /tmp/reti.json tests/eventlog/pm4py_reference.json
    uv run python scripts/pm4py_reference.py compare tests/eventlog/pm4py_reference.json

Le reti: il processo di acquisto del benchmark con i suoi percorsi veri, e reti
casuali (scelte, rami paralleli, cicli annidati) con percorsi pieni di errori.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "datasets" / "bpic2019-demo"
#: Lo scarto ammesso (riga Fitness e Precision di `docs/vpt/MATRICE-BPIC19.md`).
TOLERANCE = 0.001
Variants = Counter[tuple[str, ...]]


# --------------------------------------------------------------------------- #
# Ambiente di DeliR: reti e percorsi
# --------------------------------------------------------------------------- #


def _case(name: str, xml: str, variants: Variants) -> dict[str, Any]:
    from backend.eventlog.conformance import build_petri_net

    net = build_petri_net(xml, relevant_elements={element for trace in variants for element in trace})
    return {
        "name": name,
        "bpmn": xml,
        "transitions": [[t.id, t.element_id, t.consume, t.produce] for t in net.transitions],
        "variants": [[list(trace), cases] for trace, cases in variants.items()],
    }


def _purchase() -> dict[str, Any]:
    from defusedxml import ElementTree

    xml = (DEMO / "processo-raccontato.bpmn").read_text(encoding="utf-8")
    steps = {e.attrib["name"]: e.attrib["id"] for e in ElementTree.fromstring(xml).iter() if e.tag.lower().endswith("task")}
    with (DEMO / "acquisti-imballaggi.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(dict.fromkeys(tuple(row) for row in list(csv.reader(handle))[1:]))
    cases: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for case, activity, moment, *_ in rows:
        cases[case].append((moment, activity))
    return _case("acquisti", xml, Counter(
        tuple(steps[activity] for _, activity in sorted(events, key=lambda event: event[0]) if activity in steps)
        for events in cases.values()
    ))


class _Model:
    """Un BPMN casuale a blocchi: compiti, sequenze, scelte, paralleli e cicli."""

    def __init__(self, dice: random.Random) -> None:
        self.dice = dice
        self.nodes: list[tuple[str, str]] = []
        self.flows: list[tuple[str, str]] = []
        first, last = self._block(3)
        start, end = self._node("startEvent"), self._node("endEvent")
        self.flows += [(start, first), (last, end)]

    @property
    def tasks(self) -> list[str]:
        return [node for tag, node in self.nodes if tag == "task"]

    def xml(self) -> str:
        return (
            '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="P">'
            + "".join(f'<{tag} id="{node}"/>' for tag, node in self.nodes)
            + "".join(f'<sequenceFlow id="f{i}" sourceRef="{a}" targetRef="{b}"/>' for i, (a, b) in enumerate(self.flows))
            + "</process></definitions>"
        )

    def _node(self, tag: str) -> str:
        self.nodes.append((tag, f"n{len(self.nodes) + 1}"))
        return self.nodes[-1][1]

    def _block(self, depth: int) -> tuple[str, str]:
        chance = self.dice.random()
        if depth == 0 or chance < 0.35:
            task = self._node("task")
            return task, task
        if chance < 0.55:
            parts = [self._block(depth - 1) for _ in range(self.dice.randint(2, 3))]
            self.flows += [(before[1], after[0]) for before, after in zip(parts, parts[1:], strict=False)]
            return parts[0][0], parts[-1][1]
        if chance < 0.9:
            tag = "exclusiveGateway" if chance < 0.72 else "parallelGateway"
            split, join = self._node(tag), self._node(tag)
            for _ in range(self.dice.randint(2, 3)):
                first, last = self._block(depth - 1)
                self.flows += [(split, first), (last, join)]
            if tag == "exclusiveGateway" and self.dice.random() < 0.3:
                self.flows.append((split, join))
            return split, join
        again = self._node("exclusiveGateway")
        first, last = self._block(depth - 1)
        leave = self._node("exclusiveGateway")
        self.flows += [(again, first), (last, leave), (leave, again)]
        return again, leave


def _random(seed: int) -> dict[str, Any] | None:
    from backend.eventlog.conformance import build_petri_net

    dice = random.Random(seed)
    model = _Model(dice)
    if not 2 <= len(model.tasks) <= 14:
        return None
    net = build_petri_net(model.xml())
    variants: Variants = Counter()
    for _ in range(40):
        marking, trace = Counter(net.initial), []
        while len(trace) < 25 and (ready := [t for t in net.transitions if all(marking[p] for p in t.consume)]):
            transition = dice.choice(ready)
            marking.subtract(transition.consume)
            marking.update(transition.produce)
            if transition.element_id:
                trace.append(transition.element_id)
        if not 0 < len(trace) < 25:
            continue
        for _ in range(dice.choice([0, 0, 1, 1, 2])):
            _spoil(trace, model.tasks, dice)
        variants[tuple(trace)] += dice.randint(1, 9)
    return _case(f"casuale-{seed}", model.xml(), variants) if variants else None


def _spoil(trace: list[str], tasks: list[str], dice: random.Random) -> None:
    """Un errore: un passo saltato, uno aggiunto o due scambiati."""
    where, kind = dice.randrange(len(trace) + 1), dice.random()
    if kind < 0.4 and len(trace) > 1 and where < len(trace):
        trace.pop(where)
    elif kind < 0.7:
        trace.insert(where, dice.choice(tasks))
    elif where + 1 < len(trace):
        trace[where], trace[where + 1] = trace[where + 1], trace[where]


def export(target: Path, first: int, last: int) -> None:
    sys.path.insert(0, str(ROOT))
    cases = [_purchase(), *(case for seed in range(first, last) if (case := _random(seed)))]
    target.write_text(json.dumps(cases), encoding="utf-8")
    print(f"{len(cases)} reti in {target}")


def gaps(source: Path) -> list[tuple[str, float, float]]:
    """Per ogni rete salvata: nome, scarto di fitness e scarto di precision fra DeliR e PM4Py."""
    from backend.eventlog.conformance import check_conformance
    from backend.eventlog.model import CanonicalEvent, EventLog

    found = []
    for case in json.loads(source.read_text(encoding="utf-8")):
        events = tuple(
            CanonicalEvent(case_id=f"{index}-{copy}", activity=step, end=datetime(2020, 1, 1) + timedelta(minutes=minute))
            for index, (steps, count) in enumerate(case["variants"]) for copy in range(count)
            for minute, step in enumerate(steps)
        )
        result = check_conformance(EventLog(origin="real", events=events), case["bpmn"], {e.activity: e.activity for e in events})
        assert result.precision is not None
        found.append((case["name"], abs(result.fitness - case["fitness"]), abs(result.precision.value - case["precision"])))
    return found


def compare(source: Path) -> None:
    sys.path.insert(0, str(ROOT))
    found = gaps(source)
    for label, index in (("fitness", 1), ("precision", 2)):
        worst = max(found, key=lambda gap: gap[index])
        close = sum(gap[index] <= TOLERANCE for gap in found)
        print(f"{label}: {close} reti su {len(found)} entro {TOLERANCE}; scarto massimo {worst[index]:.4f} ({worst[0]})")


# --------------------------------------------------------------------------- #
# Ambiente di PM4Py: i valori di riferimento
# --------------------------------------------------------------------------- #


def measure_with_pm4py(source: Path, target: Path) -> None:
    import pm4py
    from pm4py.objects.log.obj import Event, EventLog, Trace
    from pm4py.objects.petri_net.obj import Marking, PetriNet
    from pm4py.objects.petri_net.utils.petri_utils import add_arc_from_to

    cases = json.loads(source.read_text(encoding="utf-8"))
    for case in cases:
        net = PetriNet(case["name"])
        places = {name: PetriNet.Place(name) for _, _, consume, produce in case["transitions"] for name in (*consume, *produce)}
        net.places.update(places.values())
        for name, label, consume, produce in case.pop("transitions"):
            transition = PetriNet.Transition(name, label)
            net.transitions.add(transition)
            for place in consume:
                add_arc_from_to(places[place], transition, net)
            for place in produce:
                add_arc_from_to(transition, places[place], net)
        log = EventLog()
        for index, (steps, count) in enumerate(case["variants"]):
            for copy in range(count):
                log.append(Trace(
                    [
                        Event({"concept:name": step, "time:timestamp": datetime(2020, 1, 1) + timedelta(minutes=minute)})
                        for minute, step in enumerate(steps)
                    ],
                    attributes={"concept:name": f"{index}-{copy}"},
                ))
        ends = Marking({places["source"]: 1}), Marking({places["sink"]: 1})
        case["fitness"] = pm4py.fitness_token_based_replay(log, net, *ends)["log_fitness"]
        case["precision"] = pm4py.precision_token_based_replay(log, net, *ends)
    target.write_text(json.dumps(cases, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    exporting = commands.add_parser("export")
    exporting.add_argument("target", type=Path)
    exporting.add_argument("--random", type=int, nargs=2, default=(0, 60), metavar=("DA", "A"))
    measuring = commands.add_parser("measure")
    measuring.add_argument("source", type=Path)
    measuring.add_argument("target", type=Path)
    comparing = commands.add_parser("compare")
    comparing.add_argument("source", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        export(args.target, *args.random)
    elif args.command == "measure":
        measure_with_pm4py(args.source, args.target)
    else:
        compare(args.source)


if __name__ == "__main__":
    main()
