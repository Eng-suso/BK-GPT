"""GT-01: processi flessibili da un modello Declare, tracce generate da MINERful.

Un modello Declare e' un insieme di vincoli (``Constraint``); ogni modello DeliR lo scrive come
espressione regolare su un carattere per attivita', dalla semantica LTLf del template (Pesic e
van der Aalst 2006; Di Ciccio et al. 2015). MINERful (``declare-log-generator``, GPL-3.0, solo
eseguito) interseca le espressioni e ne estrae le tracce con una passeggiata casuale; la classe
``Xeger`` che gli manca e' scritta qui (``declare/Xeger.java``) ed e' quella che rende il
campione riproducibile con un seme. Ogni traccia si ricontrolla qui contro ogni vincolo.

Il tempo resta del generatore SimPy: risorse, code e attese sono quelle di ``simpy_generator``;
dal modello Declare viene solo l'ordine delle attivita' di ogni caso.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from scripts import fetch_datasets
from tests.simulation.benchmark.ground_truth.company import Traces

XEGER_SOURCE = Path(__file__).resolve().parent / "declare" / "Xeger.java"
POOL_SIZE = 1000
MIN_LENGTH, MAX_LENGTH = 3, 14

type Template = Literal[
    "init", "end", "existence", "at_most_one", "response", "precedence", "chain_response",
    "responded_existence", "not_coexistence", "not_succession",
]


class UnsatisfiableModel(ValueError):
    """MINERful non trova nessuna traccia: il modello non ha esecuzioni."""


@dataclass(frozen=True)
class Constraint:
    template: Template
    a: str
    b: str = ""

    def regex(self, char: dict[str, str]) -> str:
        """L'espressione regolare del vincolo; ``char`` da' il carattere di ogni attivita'."""
        a, b = char[self.a], char.get(self.b, "")
        match self.template:
            case "init":
                return f"{a}.*"
            case "end":
                return f".*{a}"
            case "existence":
                return f".*{a}.*"
            case "at_most_one":
                return f"[^{a}]*({a}[^{a}]*)?"
            case "response":  # ogni a e' seguita prima o poi da b: dopo l'ultima a c'e' una b
                return f"[^{a}]*|.*{a}[^{a}]*{b}[^{a}]*"
            case "precedence":  # b solo dopo una a: prima della prima a nessuna b
                return f"[^{b}]*({a}.*)?"
            case "chain_response":  # ogni a e' seguita subito da b
                return f"([^{a}]|{a}{b})*"
            case "responded_existence":  # se c'e' a c'e' anche b
                return f"[^{a}]*|.*{b}.*"
            case "not_coexistence":
                return f"[^{b}]*|[^{a}]*"
            case "not_succession":  # nessuna b dopo una a
                return f"[^{a}]*({a}[^{b}]*)?"


def model(rng: random.Random, activities: list[str]) -> tuple[Constraint, ...]:
    """Un modello Declare a caso ma soddisfacibile: inizio fisso, relazioni, scelte esclusive.

    Si estrae di nuovo finche' il filtro ``_consistent`` non lo accetta: il seme resta lo stesso.
    """
    while True:
        constraints = _draw(rng, activities)
        if _consistent(constraints):
            return constraints


def _draw(rng: random.Random, activities: list[str]) -> tuple[Constraint, ...]:
    first, *rest = activities
    pick = rng.sample
    constraints = [Constraint("init", first), Constraint("at_most_one", first)]
    core = pick(rest, 2)
    constraints += [Constraint("existence", c) for c in core]
    for a, b in (pick(rest, 2) for _ in range(rng.randint(2, 3))):
        constraints.append(Constraint(rng.choice(("response", "precedence", "responded_existence")), a, b))
    a, b = pick([x for x in rest if x not in core], 2)
    constraints.append(Constraint("not_coexistence", a, b))  # due alternative che si escludono
    constraints += [Constraint("at_most_one", c) for c in pick(rest, rng.randint(1, 2))]
    if rng.random() < 0.5:
        a, b = pick(rest, 2)
        constraints.append(Constraint("chain_response", a, b))
    if rng.random() < 0.5:
        constraints.append(Constraint("end", rng.choice(core)))
    return tuple(constraints)


def _consistent(constraints: tuple[Constraint, ...]) -> bool:
    """Filtro rapido: le attivita' obbligate non si escludono e l'ultima non chiede nulla dopo di se'.

    Scarta i conflitti comuni senza chiamare Java; non li vede tutti: ``process`` ri-estrae anche
    quando MINERful non trova tracce (``UnsatisfiableModel``), che resta il controllo completo.
    """
    forced = {c.a for c in constraints if c.template in ("init", "existence")}
    grown = True
    while grown:
        before = len(forced)
        for c in constraints:
            if c.template in ("response", "responded_existence", "chain_response") and c.a in forced:
                forced.add(c.b)
            elif c.template == "precedence" and c.b in forced:
                forced.add(c.a)
        grown = len(forced) > before
    if any(c.template == "not_coexistence" and {c.a, c.b} <= forced for c in constraints):
        return False
    last = {c.a for c in constraints if c.template == "end"}
    return not any(c.template in ("response", "chain_response") and c.a in last for c in constraints)


def _alphabet(activities: list[str]) -> dict[str, str]:
    if len(activities) > 26:
        raise ValueError("al massimo 26 attivita' per modello")
    return {activity: chr(ord("a") + i) for i, activity in enumerate(activities)}


def satisfies(trace: tuple[str, ...], constraints: tuple[Constraint, ...], activities: list[str]) -> bool:
    return _checker(constraints, activities)(trace)


def _checker(constraints: tuple[Constraint, ...], activities: list[str]) -> Callable[[tuple[str, ...]], bool]:
    """Le regex del modello compilate una volta, per controllare molte tracce."""
    char = _alphabet(activities)
    patterns = [re.compile(c.regex(char)) for c in constraints]
    return lambda trace: all(p.fullmatch("".join(char[a] for a in trace)) for p in patterns)


def minerful_dir() -> Path:
    return fetch_datasets.cache_dir() / "declare-log-generator" / "DeclareDesigner" / "lib"


def available() -> bool:
    return (minerful_dir() / "MINERful.jar").is_file() and shutil.which("java") is not None and shutil.which("javac") is not None


@cache
def classpath() -> str:
    """MINERful e le sue librerie, piu' la ``Xeger`` di DeliR compilata una volta nella cache.

    La cartella porta l'impronta del sorgente e nasce con un rename atomico: processi paralleli
    non vedono mai una classe a meta', e un sorgente cambiato si ricompila da se'.
    """
    lib = minerful_dir()
    version = hashlib.sha256(XEGER_SOURCE.read_bytes()).hexdigest()[:12]
    out = fetch_datasets.cache_dir() / "delir-ground-truth" / f"java-{version}"
    if not out.is_dir():
        out.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=out.parent))
        subprocess.run(
            ["javac", "-d", str(staging), "-cp", str(lib / "automaton.jar"), str(XEGER_SOURCE)],
            check=True, capture_output=True, text=True,
        )
        try:
            staging.rename(out)
        except OSError:  # un altro processo l'ha compilata prima
            shutil.rmtree(staging, ignore_errors=True)
    return os.pathsep.join((str(out), f"{lib}/*"))


def traces(constraints: tuple[Constraint, ...], activities: list[str], seed: int, count: int = POOL_SIZE) -> tuple[tuple[str, ...], ...]:
    """``count`` tracce del modello da MINERful, ricontrollate vincolo per vincolo."""
    char = _alphabet(activities)
    back = {c: a for a, c in char.items()}
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "traces.txt"
        command = [
            "java", f"-Dgt01.seed={seed}", "-cp", classpath(), "minerful.MinerFulTracesMakerStarter",
            "-a", ":".join(char.values()), "-m", str(MIN_LENGTH), "-M", str(MAX_LENGTH), "-L", str(count),
            "-d", "none", "-oE", "string", "-oLF", str(out),
            "-r", *(c.regex(char) for c in constraints),
        ]
        subprocess.run(command, check=True, capture_output=True, text=True)
        words = [line.strip() for line in out.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not words:
        raise UnsatisfiableModel(", ".join(f"{c.template}({c.a},{c.b})" for c in constraints))
    if len(words) != count:
        raise RuntimeError(f"MINERful ha prodotto {len(words)} tracce invece di {count}: modello insoddisfacibile?")
    pool = tuple(tuple(back[c] for c in word) for word in words)
    check = _checker(constraints, activities)
    if bad := [t for t in pool if not check(t)]:
        raise RuntimeError(f"{len(bad)} tracce di MINERful violano il modello, es. {bad[0]}")
    return pool


def process(rng: random.Random, activities: list[str], seed: int) -> tuple[Traces, tuple[Constraint, ...]]:
    """Il nodo ``Traces`` di un'azienda dichiarativa e il modello Declare vero da cui viene."""
    chosen = activities[: rng.randint(6, 8)]
    while True:  # un intreccio di vincoli che _consistent non vede: si estrae un altro modello
        constraints = model(rng, chosen)
        try:
            return Traces("declare", traces(constraints, chosen, seed)), constraints
        except UnsatisfiableModel:
            continue
