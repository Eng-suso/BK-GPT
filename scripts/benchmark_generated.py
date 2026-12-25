"""DeliR su processi casuali che nessuno ha mai visto, per accorgersi se l'algoritmo ha imparato il concorso.

Dal 2020 i log di un'edizione del Process Discovery Contest vengono da varianti dello stesso processo. Qui ogni
numero di seme e' un processo diverso, con sequenze, scelte, rami paralleli, cicli, passi facoltativi, scelte
che dipendono da una scelta lontana e, se richiesto, attivita' con lo stesso nome in due punti e casi con errori.

Il voto e' quello del concorso fino al 2021: per ogni caso di prova, se segue il processo. Meta' dei casi
di prova viene dal processo vero; l'altra meta' da un processo simile ma cambiato in un punto (un ordine, una
scelta, un parallelo, un ritorno) o dalla scelta sbagliata fra due legate, e il processo vero non la ammette.
Gli errori di prova non usano ``trial``: e' con quelli che l'algoritmo sceglie, e il voto sarebbe di parte.

Con ``--family`` la verita' non e' un albero di blocchi ma una rete di un'altra forma (``generated_nets``).

    uv run python -m scripts.benchmark_generated [--from 0] [--logs 40] [--detail detailed] [--family tree]
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from statistics import fmean
from time import perf_counter

from backend.eventlog.discovery import Block, Trace
from backend.eventlog.habits import learn
from backend.eventlog.paths import Paths
from backend.eventlog.split import _drawn
from backend.eventlog.trial import alterations
from scripts import generated_nets
from scripts.generated_nets import Made

NOTHING = Block("nothing", 1)
_TRAINING, _TESTED = 1_000, 100
_LONGEST = 120

#: Che cosa ha di speciale ogni processo; a rotazione, cosi' ogni gruppo di 8 semi le prova tutte.
FEATURES = tuple(
    {"doppioni": bool(at & 1), "errori": bool(at & 2), "scelte legate": bool(at & 4)} for at in range(8)
)


def make(seed: int) -> Made:
    """Un processo casuale con il suo log e i suoi casi di prova: lo stesso seme da' sempre lo stesso."""
    features = FEATURES[seed % len(FEATURES)]
    draw = random.Random(seed)  # noqa: S311 - un campione ripetibile, non un segreto
    steps = draw.randint(10, 30)
    names = [f"P{number:02}" for number in range(steps)]
    if features["doppioni"]:
        for _ in range(draw.randint(1, 3)):
            one, other = draw.sample(range(steps), 2)
            names[one] = names[other]
    model = _process(names, draw)
    linked = _linked(model, draw) if features["scelte legate"] else None

    def case() -> Trace:
        while True:
            trace = tuple(_run(model, draw, linked, {}))
            if 0 < len(trace) <= _LONGEST:
                return trace

    training = [case() for _ in range(_TRAINING)]
    if features["errori"]:
        wrong = draw.sample(range(_TRAINING), _TRAINING // 5)
        for at, altered in zip(wrong, alterations([training[at] for at in wrong], 1), strict=False):
            training[at] = altered
    good = [case() for _ in range(_TESTED)]
    tested = [(trace, True) for trace in good] + [(trace, False) for trace in _wrong_cases(model, linked, draw)]
    return Made(Counter(training), tuple(tested), steps)


def _wrong_cases(model: Block, linked: tuple[int, int] | None, draw: random.Random) -> list[Trace]:
    """Casi di processi vicini a quello vero, che lui non ammette."""
    allowed = [Paths(one) for one in _fixed(model, linked)]
    found: list[Trace] = []
    while len(found) < _TESTED:
        changed = model if linked and draw.random() < 0.3 else _changed(model, draw)
        trace = tuple(_run(changed, draw, None, {}))
        if 0 < len(trace) <= _LONGEST and not any(paths.admits(trace) for paths in allowed):
            found.append(trace)
    return found


def _fixed(model: Block, linked: tuple[int, int] | None) -> list[Block]:
    """Il processo vero senza scelte legate: uno per ogni strada della prima, e uno per quando non ci si passa."""
    if linked is None:
        return [model]
    first, second = (next(one for one in _choices(model) if id(one) == which) for which in linked)
    never = Block("step", 1, "\0")
    pairs = [(way, second.children[at % len(second.children)]) for at, way in enumerate(first.children)]
    return [_swapped(model, {id(first): one, id(second): other}) for one, other in [*pairs, (never, second)]]


def _swapped(block: Block, new: dict[int, Block]) -> Block:
    if id(block) in new:
        return new[id(block)]
    return replace(block, children=tuple(_swapped(child, new) for child in block.children)) if block.children else block


def _blocks(block: Block) -> Iterator[Block]:
    if block.children:
        yield block
    for child in block.children:
        yield from _blocks(child)


def _changed(model: Block, draw: random.Random) -> Block:
    """Il processo con un blocco solo cambiato."""
    block = draw.choice(list(_blocks(model)))
    children = list(block.children)
    if block.kind == "loop":
        new = Block("sequence", 1, children=tuple(children))
    elif draw.random() < 0.5:
        others = [kind for kind in ("sequence", "choice", "parallel") if kind != block.kind]
        new = replace(block, kind=draw.choice(others))
    else:
        draw.shuffle(children)
        new = Block("sequence", 1, children=tuple(children[1:] if draw.random() < 0.3 else children))
    return _swapped(model, {id(block): new})


def _process(names: list[str], draw: random.Random, *, depth: int = 0) -> Block:
    if len(names) == 1:
        step = Block("step", 1, names[0])
        luck = draw.random()
        if depth and luck < 0.12:
            return Block("choice", 1, children=(step, NOTHING))
        return Block("loop", 1, children=(step, NOTHING)) if depth and luck < 0.16 else step
    kind = "sequence" if depth == 0 else draw.choices(("sequence", "choice", "parallel", "loop"), (45, 28, 17, 10))[0]
    count = 2 if kind == "loop" else min(len(names), draw.randint(2, 4))
    cuts = sorted(draw.sample(range(1, len(names)), count - 1))
    parts = [names[a:b] for a, b in zip([0, *cuts], [*cuts, len(names)], strict=True)]
    children = [_process(part, draw, depth=depth + 1) for part in parts]
    if kind == "loop" and draw.random() < 0.5:
        return Block("sequence", 1, children=(Block("loop", 1, children=(children[0], NOTHING)), children[1]))
    if kind == "choice" and draw.random() < 0.2:
        children.append(NOTHING)
    return Block(kind, 1, children=tuple(children))


def _choices(block: Block) -> Iterator[Block]:
    if block.kind == "loop":
        return  # Dentro un ciclo la scelta si rifa': non si lega.
    if block.kind == "choice":
        yield block
    for child in block.children:
        yield from _choices(child)


def _linked(model: Block, draw: random.Random) -> tuple[int, int] | None:
    """Due scelte in due punti della sequenza principale: la seconda prende la strada con lo stesso numero."""
    found = [(at, id(choice)) for at, part in enumerate(model.children) for choice in _choices(part)]
    pairs = [(one, other) for at, one in found for then, other in found if at < then]
    return draw.choice(pairs) if pairs else None


def _run(block: Block, draw: random.Random, linked: tuple[int, int] | None, taken: dict[int, int]) -> list[str]:
    if block.kind == "step":
        return [block.name]
    if block.kind == "nothing":
        return []
    if block.kind == "choice":
        at = draw.randrange(len(block.children))
        if linked and id(block) == linked[1] and linked[0] in taken:
            at = taken[linked[0]] % len(block.children)
        taken[id(block)] = at
        return _run(block.children[at], draw, linked, taken)
    if block.kind == "loop":
        done = _run(block.children[0], draw, linked, taken)
        while draw.random() < 0.3:
            done += _run(block.children[1], draw, linked, taken) + _run(block.children[0], draw, linked, taken)
        return done
    parts = [_run(child, draw, linked, taken) for child in block.children]
    if block.kind == "sequence":
        return [step for part in parts for step in part]
    order = [at for at, part in enumerate(parts) for _ in part]
    draw.shuffle(order)
    waiting = [iter(part) for part in parts]
    return [next(waiting[at]) for at in order]


def _of_family(seed: int, family: str) -> Made:
    features = FEATURES[seed % 4]  # Le scelte legate le decide la famiglia.
    return generated_nets.make(seed, family, noise=0.2 if features["errori"] else 0.0, repeated=features["doppioni"])


def measure(seed: int, detail: str = "detailed", drawing: Callable[[Counter[Trace]], Block] | None = None, *, family: str = "tree") -> dict:
    made = make(seed) if family == "tree" else _of_family(seed, family)
    start = perf_counter()
    block = drawing(made.training) if drawing else _drawn(made.training, detail)
    seconds = perf_counter() - start
    paths = Paths(block)
    habits = learn(made.training, drawing=block)
    right: dict[bool, list[bool]] = {True: [], False: []}
    for trace, good in made.tested:
        right[good].append((paths.admits(trace) and not habits.unusual(trace)) == good)
    positive, negative = fmean(right[True]), fmean(right[False])
    both = 2 * positive * negative / (positive + negative) if positive + negative else 0.0
    return {"seed": seed, "steps": made.steps, **FEATURES[seed % (8 if family == "tree" else 4)], "P": positive, "N": negative, "F": both, "seconds": seconds}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="first", type=int, default=0, help="primo seme: un intervallo nuovo sono processi mai visti")
    parser.add_argument("--logs", type=int, default=40)
    parser.add_argument("--detail", choices=("essential", "balanced", "detailed"), default="detailed")
    parser.add_argument("--family", choices=("tree", *generated_nets.FAMILIES), default="tree")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    seeds = range(args.first, args.first + args.logs)
    with ProcessPoolExecutor(args.workers) as pool:
        found = list(pool.map(partial(measure, detail=args.detail, family=args.family), seeds))
    report(found)


def report(found: list[dict]) -> None:
    groups: dict[str, list[dict]] = defaultdict(list)
    for one in found:
        groups["tutti"].append(one)
        groups["con " + ", ".join(name for name in FEATURES[7] if one[name]) if any(one[name] for name in FEATURES[7]) else "semplici"].append(one)
    for name, ones in groups.items():
        print(json.dumps({
            "gruppo": name, "log": len(ones), **{key: round(100 * fmean(one[key] for one in ones), 1) for key in "PNF"},
            "secondi": round(fmean(one["seconds"] for one in ones), 1), "sotto 98": sum(one["F"] < 0.98 for one in ones),
        }, ensure_ascii=False))
    print("peggiori:", ", ".join(f"{one['seed']} {one['F']:.2f}" for one in sorted(found, key=lambda one: one["F"])[:12]))


if __name__ == "__main__":
    main()
