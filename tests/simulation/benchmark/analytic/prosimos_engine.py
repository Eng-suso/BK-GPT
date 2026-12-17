"""ANA-01: una ``Network`` eseguita su Prosimos 2.1 attraverso l'IR del prodotto.

Il percorso e' quello del prodotto: ``SimulationModel`` -> ``compile_for_prosimos`` -> Prosimos.
Il BPMN si costruisce dalla rete: un task per stazione, un gateway esclusivo dopo ogni stazione con
piu' di un'uscita (le probabilita' sono quelle dell'instradamento) e uno davanti a ogni stazione con
piu' di un ingresso. Calendari 24/7, una risorsa per stazione con ``amount = c``.

Serve Prosimos nell'interprete (Python 3.11-3.12, ``ops/prosimos/runner/requirements-test.txt``).
"""

from __future__ import annotations

import json
import random
import tempfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

from backend.simulation.ir import compile_for_prosimos
from backend.simulation.ir.model import (
    Activity,
    Arrival,
    Assignment,
    Branch,
    Calendar,
    CalendarPeriod,
    Exponential,
    Gateway,
    Resource,
    ResourcePool,
    SimulationModel,
)

from tests.simulation.benchmark.analytic.queueing import Network, Visit

START = "2026-01-05T00:00:00.000000+00:00"
# Prosimos estrae l'esponenziale scartando i valori oltre il massimo: a 40 medie la coda tagliata
# pesa e^-40 sulla media, cioe' niente.
_TAIL = 40.0

_ALWAYS = Calendar(
    id="sempre",
    name="Sempre",
    periods=(CalendarPeriod(from_day="MONDAY", to_day="SUNDAY", begin="00:00:00.000", end="23:59:59.999"),),
)


def _exponential(mean: float) -> Exponential:
    return Exponential(mean=mean, minimum=0, maximum=mean * _TAIL)


def _targets(network: Network) -> tuple[list[list[tuple[str, float]]], list[tuple[str, float]]]:
    """Per ogni stazione, le uscite ``(id destinazione, probabilita')``; e gli ingressi dallo start."""
    ids = [s.id for s in network.stations]
    out = []
    for i, row in enumerate(network.routing):
        targets = [(ids[j], p) for j, p in enumerate(row) if p > 0]
        if network.exit_probability(i) > 1e-12:
            targets.append(("Fine", network.exit_probability(i)))
        out.append(targets)
    entries = [(ids[j], p) for j, p in enumerate(network.entry) if p > 0]
    return out, entries


def build(network: Network) -> tuple[str, SimulationModel]:
    """Il BPMN e il modello IR della rete."""
    outs, entries = _targets(network)
    incoming: dict[str, int] = {}
    for target, _ in [*entries, *(t for targets in outs for t in targets)]:
        incoming[target] = incoming.get(target, 0) + 1

    nodes = ['<startEvent id="Inizio"/>', '<endEvent id="Fine"/>']
    flows: list[tuple[str, str, str]] = []
    gateways: list[Gateway] = []

    def entry_of(target: str) -> str:
        return f"J_{target}" if incoming[target] > 1 else target

    def connect(source: str, targets: list[tuple[str, float]]) -> None:
        if len(targets) == 1:
            flows.append((f"F_{source}_{targets[0][0]}", source, entry_of(targets[0][0])))
            return
        split = f"G_{source}"
        nodes.append(f'<exclusiveGateway id="{split}"/>')
        flows.append((f"F_{source}_split", source, split))
        branches = []
        for target, p in targets:
            flow = f"F_{source}_{target}"
            flows.append((flow, split, entry_of(target)))
            branches.append(Branch(flow_id=flow, probability=p))
        gateways.append(Gateway(element_id=split, branches=tuple(branches)))

    for target, count in incoming.items():
        if count > 1:
            nodes.append(f'<exclusiveGateway id="J_{target}"/>')
            flows.append((f"F_J_{target}", f"J_{target}", target))
    connect("Inizio", entries)
    for station, targets in zip(network.stations, outs, strict=True):
        nodes.append(f"<task id={quoteattr(station.id)} name={quoteattr(station.id)}/>")
        connect(station.id, targets)

    body = "\n    ".join(
        nodes + [f'<sequenceFlow id="{f}" sourceRef="{s}" targetRef="{t}"/>' for f, s, t in flows]
    )
    bpmn = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" id="ana01" '
        'targetNamespace="http://delir.local/ana01">\n'
        f'  <process id="{network.name}" isExecutable="false">\n    {body}\n  </process>\n</definitions>\n'
    )
    model = SimulationModel(
        arrival=Arrival(interarrival=_exponential(network.mean_interarrival), calendar_id=_ALWAYS.id),
        calendars=(_ALWAYS,),
        pools=(
            ResourcePool(
                id="stazioni",
                name="Stazioni",
                resources=tuple(
                    Resource(id=f"R_{s.id}", name=s.id, cost_per_hour=0, amount=s.servers, calendar_id=_ALWAYS.id)
                    for s in network.stations
                ),
            ),
        ),
        activities=tuple(
            Activity(
                element_id=s.id,
                name=s.id,
                assignments=(Assignment(resource_id=f"R_{s.id}", duration=_exponential(s.mean_service)),),
            )
            for s in network.stations
        ),
        gateways=tuple(gateways),
    )
    return bpmn, model


def run(network: Network, cases: int, seed: int) -> list[Visit]:
    """Una replica: ``cases`` casi su Prosimos, le visite dal log."""
    import numpy
    from prosimos.simulation_engine import run_simulation

    bpmn, model = build(network)
    random.seed(seed)
    numpy.random.seed(seed)
    with tempfile.TemporaryDirectory() as tmp:
        bpmn_path, scenario, log = Path(tmp) / "m.bpmn", Path(tmp) / "s.json", Path(tmp) / "log.csv"
        bpmn_path.write_text(bpmn, encoding="utf-8")
        scenario.write_text(json.dumps(compile_for_prosimos(model)))
        run_simulation(str(bpmn_path), str(scenario), cases, None, str(log), START)
        return parse_log(log.read_text())


def parse_log(text: str) -> list[Visit]:
    import csv
    import io
    from datetime import datetime

    def ts(raw: str) -> float:
        return datetime.fromisoformat(raw.replace(" ", "T")).timestamp()

    return [
        Visit(row["case_id"], row["activity"], ts(row["enable_time"]), ts(row["start_time"]), ts(row["end_time"]))
        for row in csv.DictReader(io.StringIO(text))
    ]
