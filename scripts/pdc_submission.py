"""La consegna al Process Discovery Contest 2027: DeliR da riga di comando, senza server ne' database.

Il concorso chiama due programmi, con percorsi senza estensione (``packaging/pdc2027``):

    Discover.bat <log di addestramento> <modello>
    Classify.bat <log di prova> <log base> <modello> <log classificato>

Il modello e' un file solo, ``<modello>.delir``: il BPMN e le abitudini, che un disegno non sa dire. Un caso di
prova e' positivo se si allontana dal modello meno del caso nella stessa posizione del log base.

Le funzioni sono quelle che il prodotto usa per «Disegno dai dati» e per confrontare i casi: qui c'e' solo la
lettura e la scrittura dei file del concorso. I casi segnati sbagliati (``pdc:isPos`` falso) non si imparano.
"""

from __future__ import annotations

import argparse
import os
import pickle
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import inf
from pathlib import Path
from xml.etree.ElementTree import Element, ElementTree, SubElement, register_namespace

from defusedxml.ElementTree import parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Chi compila il BPMN importa anche moduli che vogliono un indirizzo di database: nessuno lo apre.
os.environ.setdefault("WORKSPACE_DATABASE_URL", "postgresql+psycopg://nessuno@127.0.0.1:1/nessuno")

from backend.eventlog import questions, workbench  # noqa: E402
from backend.eventlog.alignment import Corrections, drawn_blocks  # noqa: E402
from backend.eventlog.drawing import draw  # noqa: E402
from backend.eventlog.habits import Habits  # noqa: E402
from backend.eventlog.mapping import ColumnMapping, apply_mapping  # noqa: E402
from backend.eventlog.readers import read_table  # noqa: E402
from backend.simulation.bpmn_normalizer import normalize_bpmn_for_prosimos  # noqa: E402
from scripts.benchmark_pdc import MAPPING, Distance, Trace, children, distance, is_positive, to_xes, trace_of  # noqa: E402


@dataclass(frozen=True, slots=True)
class Model:
    bpmn_xml: str
    #: Attivita' del log -> elemento del disegno; ``None`` se il disegno non ce l'ha.
    matches: dict[str, str | None]
    habits: Habits


def discover(cases: Sequence[Trace]) -> Model:
    """Il disegno e le abitudini dei casi, come «Disegno dai dati» con il dettaglio completo."""
    log = _opened("addestramento.xes", ((f"caso {n}", case) for n, case in enumerate(cases)))
    sketch = questions.cut_out(log, column=None, value=None, detail="detailed").sketch
    drawing = draw(sketch.block, name="Process Discovery Contest")
    xml = normalize_bpmn_for_prosimos(drawing.xml)
    matches = {**dict.fromkeys((step.activity for step in sketch.left_out), None), **drawing.elements}
    return Model(xml, matches, questions.learn_habits(log, bpmn_xml=xml, matches=matches))


def classify(model: Model, test: Sequence[Trace], base: Sequence[Trace]) -> list[bool]:
    """Per ogni caso di prova, se si allontana dal modello meno del caso base nella stessa posizione."""
    if len(test) != len(base):
        raise ValueError(f"il log di prova ha {len(test)} casi e quello base {len(base)}")
    both = [*test, *base]
    log = _opened("prova.xes", ((str(n), case) for n, case in enumerate(both)))
    found = questions.count_corrections(log, bpmn_xml=model.bpmn_xml, matches=model.matches, usual=model.habits)
    away: dict[int, Distance] = {
        int(case.case_id): distance(both[int(case.case_id)], case.corrections, case.rarity) for case in found.cases
    }
    if len(away) < len(both):
        # Un caso senza passi non entra in un event log: si misura da se'.
        block = drawn_blocks(model.bpmn_xml, model.matches)
        empty = distance((), Corrections(block).of(()) if block else inf, model.habits.rarity(()))
        away = {n: empty for n, case in enumerate(both) if not case} | away
    return [away[n] < away[n + len(test)] for n in range(len(test))]


def _opened(name: str, cases: Iterable[tuple[str, Trace]]) -> workbench.Prepared:
    table = read_table(name, to_xes(cases), None)
    mapping = ColumnMapping.model_validate(MAPPING)
    log, quality = apply_mapping(table, mapping, source_name=name)
    return workbench.Prepared(table, mapping, log, quality)


# --------------------------------------------------------------------------- #
# I file del concorso
# --------------------------------------------------------------------------- #


def _read(path: Path) -> tuple[ElementTree, list[Element]]:
    tree = parse(path)
    return tree, children(tree.getroot(), "trace")


def _write_classified(tree: ElementTree, traces: Sequence[Element], votes: Sequence[bool], path: Path) -> None:
    """Il log di prova com'era, con ``pdc:isPos`` su ogni caso."""
    root = tree.getroot()
    assert root is not None
    space = root.tag[: root.tag.index("}") + 1] if root.tag.startswith("{") else ""
    if space:
        register_namespace("", space[1:-1])
    for trace, vote in zip(traces, votes, strict=True):
        for old in [child for child in trace if child.get("key") == "pdc:isPos"]:
            trace.remove(old)
        mark = SubElement(trace, f"{space}boolean", key="pdc:isPos", value="true" if vote else "false")
        # Gli attributi del caso vengono prima dei suoi eventi.
        trace.remove(mark)
        trace.insert(0, mark)
    path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(path, encoding="UTF-8", xml_declaration=True)


def _with(path: str, extension: str) -> Path:
    """Non ``with_suffix``: un nome con un punto perderebbe un pezzo."""
    return Path(f"{path}{extension}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DeliR per il Process Discovery Contest")
    commands = parser.add_subparsers(dest="command", required=True)
    learn = commands.add_parser("discover")
    judge = commands.add_parser("classify")
    for command, names in ((learn, ("training", "model")), (judge, ("test", "base", "model", "classified"))):
        for name in names:
            command.add_argument(name)
    args = parser.parse_args(argv)
    path = _with(args.model, ".delir")
    if args.command == "discover":
        _, traces = _read(_with(args.training, ".xes"))
        model = discover([trace_of(trace) for trace in traces if is_positive(trace) is not False])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(model))
        return 0
    tree, test = _read(_with(args.test, ".xes"))
    _, base = _read(_with(args.base, ".xes"))
    # Il modello lo ha scritto ``discover`` su questa macchina: non e' un file che arriva da fuori.
    model = pickle.loads(path.read_bytes())  # noqa: S301
    votes = classify(model, [trace_of(trace) for trace in test], [trace_of(trace) for trace in base])
    _write_classified(tree, test, votes, _with(args.classified, ".xes"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
