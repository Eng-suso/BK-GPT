"""I cicli di vita di DeliR contro gli algoritmi a oggetti pubblicati, misurati da programmi indipendenti.

Tre confronti, sugli stessi log pubblici:

1. ``graph``: attivita', passaggi, inizi e fini di ogni tipo di oggetto contro l'object-centric directly-follows
   graph di PM4Py. Devono essere uguali.
2. ``types``: per ogni tipo, il disegno di DeliR contro l'Inductive Miner, che e' cio' con cui PM4Py costruisce la
   rete di Petri a oggetti (van der Aalst e Berti, 2020), e contro la sua variante che ignora i passaggi rari (IMf, 0,2).
   Fitness e precision sono di PM4Py, con gli allineamenti: un passo che il disegno non ha e' un errore.
3. ``whole``: le reti unite sulle attivita' condivise, con fitness e precision a oggetti di Adams e van der Aalst
   (2021) calcolate da ocpa, il programma degli autori.

PM4Py (AGPL) e ocpa (MIT) girano in ambienti a parte e non entrano nel prodotto:

    uv run python -m scripts.lifecycle_reference export ocel-order-management order-management.json /tmp/om.json
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 python scripts/lifecycle_reference.py graph /tmp/om.json
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 python scripts/lifecycle_reference.py types /tmp/om.json
    uv run --no-project --python 3.10 --with ocpa==1.3.4 python scripts/lifecycle_reference.py whole /tmp/om.json --only orders items packages

Ogni comando aggiunge i suoi numeri allo stesso file; ``summary`` li raccoglie in ``docs/vpt/bench-oc/lifecycles.json``.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import random
import signal
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "lifecycles.json"
#: Oggetti per tipo su cui si misurano fitness e precision, sempre gli stessi; e passi oltre i quali un allineamento non finisce.
SAMPLE, LONGEST = 200, 60
#: Secondi per allineare un caso: se una rete non ci riesce il caso esce dal confronto di tutte.
PATIENCE = 5.0
#: Con meno oggetti misurati, e altri rimasti fuori tempo, un punteggio non entra nella media.
ENOUGH = 10
#: E per la precision di una rete su tutto il campione.
PRECISION_PATIENCE = 300
#: Eventi, i primi nel tempo, su cui si misurano le reti intere: contengono tutto cio' che e' successo prima di ognuno.
WINDOW = 150

Net = dict[str, Any]


# --------------------------------------------------------------------------- #
# Ambiente di DeliR
# --------------------------------------------------------------------------- #


def export(dataset: str, file: str, target: Path) -> None:
    from backend.eventlog.conformance import build_petri_net, step_names
    from backend.eventlog.lifecycles import draw_lifecycle, lifecycles, seen_from
    from backend.eventlog.linked import ACTIVITY, TIMESTAMP
    from backend.eventlog.mapping import ColumnMapping, apply_mapping
    from backend.eventlog.readers import read_table
    from backend.eventlog.workbench import Prepared
    from scripts.fetch_datasets import dataset_path, load_manifest

    path = dataset_path(load_manifest()[dataset]) / file
    table = read_table(path.name, path.read_bytes())
    assert table.linked is not None
    first = next(name for name, (_, events) in table.linked.counts.items() if events)
    mapping = ColumnMapping(case_id=(first,), activity=(ACTIVITY,), timestamp=TIMESTAMP)
    prepared = Prepared(table, mapping, *apply_mapping(table, mapping))
    started = time.monotonic()
    found = lifecycles(prepared)
    overview = round(time.monotonic() - started, 1)
    types: dict[str, Any] = {}
    for one in found.types:
        log, _ = apply_mapping(table, seen_from(mapping, table, one.name))
        paths = [path for paths in log.paths().values() for path in paths]
        started = time.monotonic()
        drawn = draw_lifecycle(prepared, object_type=one.name, detail="balanced")
        # Un'attivita' puo' avere piu' riquadri: il nome si legge da ognuno.
        names = step_names(drawn.drawing.xml)
        net = build_petri_net(drawn.drawing.xml)
        types[one.name] = {
            "objects": one.objects, "events": one.events, "seconds": round(time.monotonic() - started, 1),
            "steps": len(drawn.steps), "left_out": len(drawn.left_out),
            "activities": Counter(step for path in paths for step in path),
            "starts": Counter(path[0] for path in paths), "ends": Counter(path[-1] for path in paths),
            "edges": [[*pair, times] for pair, times in Counter(
                pair for path in paths for pair in zip(path, path[1:], strict=False)).items()],
            "paths": {case: paths[0] for case, paths in log.paths().items()},
            "net": {"transitions": [[t.id, names.get(t.element_id or ""), t.consume, t.produce] for t in net.transitions]},
        }
        print(f"{one.name}: {one.objects} oggetti, {len(drawn.steps)} passi, {types[one.name]['seconds']} s", file=sys.stderr, flush=True)
    window = sorted(table.linked.source.events, key=lambda event: event.time)
    refs = table.linked.refs
    target.write_text(json.dumps({
        "log": f"{dataset}/{file}", "path": str(path), "overview_seconds": overview, "types": types,
        "events": [[event.type, [[refs[link.target].type, link.target] for link in event.links]] for event in window[:20 * WINDOW]],
    }), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Ambiente di PM4Py
# --------------------------------------------------------------------------- #


def _ocel(path: str) -> Any:
    import pm4py

    if not path.endswith("sqlite"):
        return pm4py.read_ocel2_json(path)
    return _in_file_order(pm4py.read_ocel2_sqlite(path), path)


def _in_file_order(ocel: Any, path: str) -> Any:
    """Gli eventi dello stesso istante nell'ordine della tabella ``event``, come li legge DeliR.

    PM4Py li mette in fila per tipo di evento: se meta' del log ha istanti condivisi i passaggi sarebbero diversi
    senza che nessuno dei due sbagli. Si sposta ognuno di un milionesimo di secondo dopo il precedente.
    """
    import sqlite3
    from contextlib import closing

    import pandas as pd

    # Con il tipo accanto: il solo codice si leggerebbe dal suo indice, in un altro ordine.
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as base:
        place = {event: at for at, (event, _) in enumerate(base.execute("SELECT ocel_id, ocel_type FROM event"))}
    whole = sorted(zip(ocel.events[ocel.event_timestamp], ocel.events[ocel.event_id_column], strict=True), key=lambda one: (one[0], place[one[1]]))
    moved: dict[str, Any] = {}
    last, ahead = None, 0
    for when, event in whole:
        ahead = ahead + 1 if when == last else 0
        last = when
        moved[event] = when + pd.Timedelta(microseconds=ahead)
    for table in (ocel.events, ocel.relations):
        table[ocel.event_timestamp] = table[ocel.event_id_column].map(moved)
        table.sort_values([ocel.event_timestamp, ocel.event_id_column], inplace=True, kind="stable")
        table.reset_index(drop=True, inplace=True)
    return ocel


def graph(data: dict[str, Any]) -> dict[str, Any]:
    """Quanti conteggi, e quanti diversi, fra i nostri e quelli del grafo di PM4Py."""
    import pm4py

    theirs = pm4py.discover_ocdfg(_ocel(data["path"]))
    counted = {
        "activities": theirs["activities_ot"]["total_objects"], "starts": theirs["start_activities"]["total_objects"],
        "ends": theirs["end_activities"]["total_objects"], "edges": theirs["edges"]["total_objects"],
    }
    compared: Counter[str] = Counter()
    different: dict[str, list[Any]] = {}
    for kind, by_type in counted.items():
        for name in set(by_type) | set(data["types"]):
            mine = data["types"].get(name, {}).get(kind, {})
            ours = {(one, other): times for one, other, times in mine} if kind == "edges" else mine
            reference = {key: len(objects) for key, objects in by_type.get(name, {}).items()}
            compared[kind] += len(set(ours) | set(reference))
            for key in set(ours) | set(reference):
                if ours.get(key, 0) != reference.get(key, 0):
                    different.setdefault(kind, []).append([name, key, ours.get(key, 0), reference.get(key, 0)])
    return {"compared": dict(compared), "different": different}


def _petri(net: Net) -> tuple[Any, Any, Any]:
    from pm4py.objects.petri_net.obj import Marking, PetriNet
    from pm4py.objects.petri_net.utils.petri_utils import add_arc_from_to

    made = PetriNet("delir")
    places = {name: PetriNet.Place(name) for _, _, consume, produce in net["transitions"] for name in (*consume, *produce)}
    made.places.update(places.values())
    for name, label, consume, produce in net["transitions"]:
        transition = PetriNet.Transition(name, label)
        made.transitions.add(transition)
        for place in consume:
            add_arc_from_to(places[place], transition, made)
        for place in produce:
            add_arc_from_to(transition, places[place], made)
    return made, Marking({places["source"]: 1}), Marking({places["sink"]: 1})


def _written(net: Any, start: Any, end: Any) -> Net:
    """Una rete di PM4Py nello stesso formato di quelle di DeliR."""
    first, last = {place.name for place in start}, {place.name for place in end}
    named = {place: "source" if place.name in first else "sink" if place.name in last else str(place.name) for place in net.places}
    return {"transitions": [
        [str(at), t.label, [named[arc.source] for arc in t.in_arcs], [named[arc.target] for arc in t.out_arcs]]
        for at, t in enumerate(net.transitions)
    ]}


def _log(paths: list[list[str]]) -> Any:
    from datetime import datetime, timedelta

    from pm4py.objects.log.obj import Event, EventLog, Trace

    return EventLog([
        Trace([Event({"concept:name": step, "time:timestamp": datetime(2020, 1, 1) + timedelta(minutes=at)}) for at, step in enumerate(path)],
              attributes={"concept:name": str(number)})
        for number, path in enumerate(paths)
    ])


def types(data: dict[str, Any], only: list[str], size: int) -> None:
    import pm4py
    from pm4py.algo.conformance.alignments.petri_net import algorithm as alignments
    from pm4py.algo.evaluation.precision import algorithm as precision

    signal.signal(signal.SIGALRM, _give_up)
    for name in only or data["types"]:
        one = data["types"][name]
        paths = list(one["paths"].values())
        whole = _log(paths)
        nets = {
            "delir": _petri(one["net"]),
            "inductive": pm4py.discover_petri_net_inductive(whole),
            "inductive_rare": pm4py.discover_petri_net_inductive(whole, noise_threshold=0.2),
        }
        one["nets"] = {key: _written(*net) for key, net in nets.items() if key != "delir"} | {"delir": one["net"]}
        short = [path for path in paths if len(path) <= LONGEST]
        one["too_long"] = len(paths) - len(short)
        if len(short) < len(paths) / 2:
            one["scores"] = None
            print(f"{name}: {one['too_long']} oggetti su {len(paths)} con più di {LONGEST} passi: non si allineano", flush=True)
            continue
        picked = sorted(random.Random(0).sample(range(len(short)), min(size, len(short))))
        sample = [short[at] for at in picked]
        # Lo stesso percorso si allinea una volta.
        fits: dict[str, dict[tuple[str, ...], float | None]] = {}
        for key, net in nets.items():
            fits[key] = {}
            for path in sorted({tuple(path) for path in sample}):
                aligned = alignments.apply(_log([list(path)]), *net, parameters={"max_align_time_trace": PATIENCE, "show_progress_bar": False})[0]
                fits[key][path] = aligned["fitness"] if aligned else None
        kept = [path for path in sample if all(fit[tuple(path)] is not None for fit in fits.values())]
        one["sample"], one["out_of_time"] = len(kept), len(sample) - len(kept)
        one["scores"] = {}
        for key, net in nets.items():
            fit = sum(fits[key][tuple(path)] or 0.0 for path in kept) / len(kept)
            signal.alarm(PRECISION_PATIENCE)
            try:
                exact = precision.apply(_log(kept), *net, variant=precision.Variants.ALIGN_ETCONFORMANCE, parameters={"show_progress_bar": False})
            except TimeoutError:
                # Rete troppo larga per la misura pubblicata: si dichiara, non si stima.
                one["scores"][key] = {"fitness": round(fit, 4), "precision": None, "f": None}
                continue
            finally:
                signal.alarm(0)
            one["scores"][key] = _score(fit, exact)
        print(name, one["sample"], one["scores"], flush=True)


def _give_up(*_: object) -> None:
    raise TimeoutError


def _score(fitness: float, precision: float) -> dict[str, float]:
    both = 2 * fitness * precision / (fitness + precision) if fitness + precision else 0.0
    return {"fitness": round(fitness, 4), "precision": round(precision, 4), "f": round(both, 4)}


# --------------------------------------------------------------------------- #
# Ambiente di ocpa
# --------------------------------------------------------------------------- #


def whole(data: dict[str, Any], only: list[str], window: int, method: str) -> dict[str, Any]:
    """Fitness e precision a oggetti della rete unita, sugli eventi dei tipi ``only`` all'inizio del log.

    I contesti si contano qui, come li definisce l'articolo: cio' che e' successo prima di un evento a tutti gli oggetti a cui si lega.
    Gli stati che la rete raggiunge e i due numeri li calcola ocpa.
    """
    from ocpa.algo.conformance.precision_and_fitness.variants import replay_context as ocpa

    events = [[step, {kind: [i for k, i in objects if k == kind] for kind in only}] for step, objects in data["events"]]
    events = [one for one in events if any(one[1].values())][:window]
    before: list[set[int]] = []
    last: dict[tuple[str, str], int] = {}
    for at, (_, objects) in enumerate(events):
        past: set[int] = set()
        for one in ((kind, i) for kind, ids in objects.items() for i in ids):
            if one in last:
                past |= {last[one]} | before[last[one]]
            last[one] = at
        before.append(past)
    net = _object_net({kind: data["types"][kind]["nets"][method] for kind in only}, events)
    log_enabled: dict[int, set[str]] = {}
    model_enabled: dict[int, set[str]] = {}
    contexts = []
    slow = 0
    for at, (step, _) in enumerate(events):
        around = {(kind, i) for one in (*before[at], at) for kind, ids in events[one][1].items() for i in ids}
        context: dict[str, Counter[tuple[str, ...]]] = {}
        for kind, i in sorted(around):
            prefix = tuple(events[one][0] for one in sorted(before[at]) if i in events[one][1][kind])
            context.setdefault(kind, Counter())[prefix] += 1
        key = ocpa.context_to_string(context)
        contexts.append(key)
        log_enabled.setdefault(key, set()).add(step)
        if key in model_enabled:
            continue
        binding = [(events[one][0], {kind: list(ids) for kind, ids in events[one][1].items()}) for one in sorted(before[at])]
        began = time.monotonic()
        with contextlib.redirect_stdout(io.StringIO()) as said:
            (_, found), _ = ocpa.calculate_single_event(context, binding, only, net)
        # Oltre 70.000 stati ocpa lascia l'evento a metà, lo stampa e risponde con quello che ha trovato fin lì.
        if "Aborting" in said.getvalue():
            return {"types": only, "events": len(events), "gave_up_at": at}
        slow = max(slow, round(time.monotonic() - began))
        model_enabled[key] = found
    precisions, fits = [], []
    for key in contexts:
        both = log_enabled[key] & model_enabled[key]
        fits.append(len(both) / len(log_enabled[key]))
        if both:
            precisions.append(len(both) / len(model_enabled[key]))
    return {
        "types": only, "events": len(events), "contexts": len(set(contexts)), "slowest_seconds": slow,
        **_score(sum(fits) / len(fits), sum(precisions) / len(precisions) if precisions else 0.0),
    }


def _object_net(nets: dict[str, Net], events: list[Any]) -> Any:
    """Le reti dei tipi unite sulle attivita' con lo stesso nome; un arco e' variabile se l'attivita' tocca piu' oggetti del tipo insieme."""
    from ocpa.objects.oc_petri_net.obj import ObjectCentricPetriNet as Net_

    several = {(step, kind) for step, objects in events for kind, ids in objects.items() if len(ids) != 1}
    made = Net_()
    shared: dict[str, Any] = {}
    for kind, net in nets.items():
        names = {name for _, _, consume, produce in net["transitions"] for name in (*consume, *produce)}
        places = {name: Net_.Place(f"{kind}:{name}", kind, initial=name == "source", final=name == "sink") for name in names}
        made.places.update(places.values())
        for name, label, consume, produce in net["transitions"]:
            if label is None:
                transition = Net_.Transition(f"{kind}:{name}", silent=True)
            else:
                transition = shared.setdefault(label, Net_.Transition(label, label=label))
            made.transitions.add(transition)
            for arc in (*(Net_.Arc(places[one], transition, variable=(label, kind) in several) for one in consume),
                        *(Net_.Arc(transition, places[one], variable=(label, kind) in several) for one in produce)):
                made.add_arc(arc)
    # ocpa fonde gli stati con gli stessi gettoni e tiene il primo che incontra: i suoi insiemi seguono gli indirizzi di memoria,
    # e i due numeri cambierebbero a ogni lancio. In ordine di nome sono sempre gli stessi.
    for transition in made.transitions:
        transition._Transition__in_arcs = sorted(transition.in_arcs, key=lambda arc: arc.source.name)
        transition._Transition__out_arcs = sorted(transition.out_arcs, key=lambda arc: arc.target.name)
    made._ObjectCentricPetriNet__transitions = sorted(made.transitions, key=lambda transition: transition.name)
    return made


# --------------------------------------------------------------------------- #


def _measured(one: dict[str, Any]) -> bool:
    """Se i punteggi di un tipo valgono nella media: tutte le reti misurate, su almeno ``ENOUGH`` oggetti o su tutti quelli che ha."""
    scores = one.get("scores")
    return bool(scores) and all(net["f"] is not None for net in scores.values()) and (one["sample"] >= ENOUGH or not one["out_of_time"])


def summary(sources: list[Path]) -> None:
    """I soli numeri, senza eventi ne' codici."""
    found = {}
    for source in sources:
        data = json.loads(source.read_text(encoding="utf-8"))
        kept = ("objects", "events", "seconds", "steps", "left_out", "too_long", "sample", "out_of_time", "scores")
        scored = [one["scores"] for one in data["types"].values() if _measured(one)]
        found[data["log"]] = {
            "overview_seconds": data["overview_seconds"], "graph": data.get("graph"),
            "types": {name: {key: one[key] for key in kept if key in one} for name, one in data["types"].items()},
            "mean_f": {key: round(sum(one[key]["f"] for one in scored) / len(scored), 4) for key in scored[0]} if scored else None,
            "whole": data.get("whole"),
        }
    RESULT.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({log: one["mean_f"] for log, one in found.items()}, indent=1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    exporting = commands.add_parser("export")
    exporting.add_argument("dataset")
    exporting.add_argument("file")
    exporting.add_argument("target", type=Path)
    for name in ("graph", "types", "whole"):
        commands.add_parser(name).add_argument("source", type=Path)
    single = commands.choices["types"]
    single.add_argument("--only", nargs="+", default=[], help="i tipi da misurare; vuoto = tutti")
    single.add_argument("--sample", type=int, default=SAMPLE, help="oggetti per tipo: meno dove i percorsi sono lunghi e tutti diversi")
    joined = commands.choices["whole"]
    joined.add_argument("--only", nargs="+", required=True)
    joined.add_argument("--window", type=int, default=WINDOW)
    commands.add_parser("summary").add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "export":
        export(args.dataset, args.file, args.target)
        return 0
    if args.command == "summary":
        summary(args.sources)
        return 0
    data = json.loads(args.source.read_text(encoding="utf-8"))
    if args.command == "graph":
        data["graph"] = graph(data)
        print(json.dumps(data["graph"], ensure_ascii=False)[:2000])
    elif args.command == "types":
        types(data, args.only, args.sample)
    else:
        if os.environ.get("PYTHONHASHSEED") != "0":  # Anche i gettoni di ocpa stanno in insiemi.
            os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"})  # noqa: S606 - questo stesso programma
        # Ogni prova col suo nome: tipi e finestra cambiano il risultato.
        tried = data.setdefault("whole", {}).setdefault(f"{' + '.join(args.only)}, {args.window} eventi", {})
        for method in ("delir", "inductive", "inductive_rare"):
            tried[method] = whole(data, args.only, args.window, method)
            print(method, tried[method], flush=True)
    args.source.write_text(json.dumps(data), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
