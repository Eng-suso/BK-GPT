"""Anomalie inserite in un log e ritrovate: quante, con quale motivo, e quanti oggetti normali si segnalano per sbaglio.

    .venv/bin/python -m scripts.anomaly_reference planted [--write]
    .venv/bin/python -m scripts.anomaly_reference clean [--write]

Che cosa si accompagna a un esito, su log in cui non dipende da nulla (``nothing``) o da una cosa sola, con altre che la
accompagnano soltanto (``causes``):

    .venv/bin/python -m scripts.anomaly_reference nothing [--write]
    .venv/bin/python -m scripts.anomaly_reference causes [--write]

Risultati in ``docs/vpt/bench-oc/anomalies.json``: solo conteggi.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.eventlog.anomalies import Anomalies, anomalies  # noqa: E402
from backend.eventlog.associations import Outcome, associations  # noqa: E402
from backend.eventlog.formats import TimestampFormat  # noqa: E402
from backend.eventlog.linked import ACTIVITY, TIMESTAMP  # noqa: E402
from backend.eventlog.mapping import ColumnMapping, apply_mapping  # noqa: E402
from backend.eventlog.readers import read_table  # noqa: E402
from backend.eventlog.workbench import Prepared  # noqa: E402
from scripts.change_reference import arrivals, every  # noqa: E402

RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "anomalies.json"
_DAY = 86_400.0

#: Specie inserite, e i motivi con cui DeliR le puo' dire.
KINDS: dict[str, tuple[str, ...]] = {
    "skipped": ("missing",), "foreign": ("activity", "together"), "repeated": ("repeat",), "moved": ("early", "late"),
    "slow": ("wait",), "wrong_performer": ("performer",), "many_linked": ("linked",),
}


@dataclass(slots=True)
class Step:
    name: str
    who: str
    #: Secondi dall'attivita' precedente.
    wait: float


@dataclass(slots=True)
class Life:
    code: str
    start: float
    steps: list[Step]
    items: int
    #: La specie inserita e l'attivita' che ne porta il segno.
    planted: tuple[str, str] | None = None


@dataclass(slots=True)
class Process:
    """Un processo inventato, da 10 a 21 attivita': un tronco, due strade alternative (una rara), un'attivita' facoltativa, due in parallelo."""

    draw: random.Random
    trunk: list[str] = field(default_factory=list)
    usual: list[str] = field(default_factory=list)
    unusual: list[str] = field(default_factory=list)
    share: float = 0.0
    optional: float = 0.0
    redo: float = 0.0
    speed: dict[str, tuple[float, float, bool]] = field(default_factory=dict)
    people: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        draw = self.draw
        self.trunk = [f"T{number}" for number in range(draw.randint(6, 12))]
        self.usual = [f"U{number}" for number in range(draw.randint(1, 3))]
        self.unusual = [f"R{number}" for number in range(draw.randint(1, 3))]
        # Una strada rara ma regolare: dal 3% al 40% degli oggetti.
        self.share = draw.choice((0.03, 0.05, 0.1, 0.4))
        self.optional, self.redo = draw.uniform(0.05, 0.6), draw.choice((0.0, 0.04, 0.2))
        teams = [[f"p{team}{one}" for one in range(draw.randint(2, 6))] for team in range(3)]
        for name in (*self.trunk, *self.usual, *self.unusual, "O", "P1", "P2"):
            self.speed[name] = (draw.uniform(0.1, 3) * _DAY, draw.uniform(0.3, 1.0), draw.random() < 0.3)
            self.people[name] = draw.choice(teams)

    def step(self, name: str) -> Step:
        middle, spread, exponential = self.speed[name]
        wait = self.draw.expovariate(1 / middle) if exponential else middle * self.draw.lognormvariate(0, spread)
        return Step(name, self.draw.choice(self.people[name]), wait)

    def live(self, code: str, start: float) -> Life:
        draw = self.draw
        names = list(self.trunk)
        middle = len(names) // 2
        branch = self.unusual if draw.random() < self.share else self.usual
        parallel = ["P1", "P2"] if draw.random() < 0.5 else ["P2", "P1"]
        extra = ["O"] if draw.random() < self.optional else []
        names[middle:middle] = [*branch, *parallel, *extra]
        if draw.random() < self.redo:
            # Una rilavorazione regolare: si torna indietro di un passo.
            names[2:2] = names[1:2]
        return Life(code, start, [self.step(name) for name in names], 1 + (draw.random() < 0.5) + (draw.random() < 0.3) + (draw.random() < 0.05))

    def plant(self, life: Life, kind: str) -> None:
        draw, steps = self.draw, life.steps
        inside = [at for at in range(1, len(steps) - 1) if steps[at].name.startswith("T") and sum(one.name == steps[at].name for one in steps) == 1]
        at = draw.choice(inside)
        name = steps[at].name
        if kind == "skipped":
            del steps[at]
        elif kind == "foreign":
            taken = {one.name for one in steps}
            name = draw.choice(("X1", "X2", "X3", *(self.unusual if taken & set(self.usual) else self.usual)))
            people = [who for team in self.people.values() for who in team]
            steps.insert(at, Step(name, draw.choice(people), draw.uniform(0.1, 1) * _DAY))
        elif kind == "repeated":
            # Quella che qualche volta si rifa' davvero non e' un'anomalia.
            allowed = [one for one in inside if steps[one].name != self.trunk[1]]
            at = draw.choice(allowed)
            name = steps[at].name
            steps.insert(draw.randint(at + 1, len(steps) - 1), self.step(name))
        elif kind == "moved":
            one = steps.pop(at)
            away = [place for place in range(1, len(steps)) if abs(place - at) >= 2] or [1 if at > 1 else len(steps) - 1]
            steps.insert(draw.choice(away), one)
        elif kind == "slow":
            middle, spread, exponential = self.speed[name]
            steps[at].wait = middle * draw.uniform(15, 40) * (2 if exponential or spread > 0.7 else 1)
        elif kind == "wrong_performer":
            others = sorted({who for team in self.people.values() for who in team} - set(self.people[name]))
            steps[at].who = draw.choice(others)
        elif kind == "many_linked":
            life.items = draw.randint(18, 40)
            name = "Articolo"
        life.planted = (kind, name)


def generated(seed: int, *, planted: bool) -> tuple[Prepared, list[Life]]:
    draw = random.Random(seed)
    process = Process(draw)
    count, days = draw.choice((800, 1200, 1800)), draw.choice((90, 200, 400))
    lives = [process.live(f"o{number:05d}", start) for number, start in enumerate(arrivals(draw, count, days, growth=draw.choice((1.0, 3.0))))]
    if planted:
        for life in draw.sample(lives, int(count * draw.uniform(0.05, 0.20))):
            process.plant(life, draw.choice(tuple(KINDS)))
    # L'estrazione si ferma a una data: gli ultimi oggetti restano aperti.
    until = max(life.start for life in lives) - draw.uniform(0, 0.1) * days * _DAY
    return prepare(lives, until), lives


def prepare(lives: Sequence[Life], until: float) -> Prepared:
    objects, events = [], []
    for life in lives:
        codes = [life.code, *(f"{life.code}-{number}" for number in range(life.items))]
        objects += [{"id": code, "type": "Articolo" if "-" in code else "Ordine", "attributes": []} for code in codes]
        when = life.start
        for number, step in enumerate(life.steps):
            when += step.wait if number else 0.0
            if when > until:
                break
            events.append({
                "id": f"e{len(events)}", "type": step.name, "time": f"{datetime.fromtimestamp(when, UTC):%Y-%m-%dT%H:%M:%SZ}",
                "attributes": [{"name": "chi", "value": step.who}], "relationships": [{"objectId": code, "qualifier": ""} for code in codes],
            })
    file = {
        "objectTypes": [{"name": name, "attributes": []} for name in ("Ordine", "Articolo")],
        "eventTypes": [{"name": name, "attributes": [{"name": "chi", "type": "string"}]} for name in sorted({event["type"] for event in events})],
        "objects": objects, "events": events,
    }
    table = read_table("log.json", json.dumps(file).encode())
    mapping = ColumnMapping(
        case_id=("Ordine",), activity=(ACTIVITY,), timestamp=TIMESTAMP, resource="chi", timestamps=TimestampFormat(timezone="UTC"),
    )
    return Prepared(table, mapping, *apply_mapping(table, mapping))


def shows(life: Life, found: Prepared) -> bool:
    """Se l'anomalia inserita e' gia' successa quando il log finisce."""
    assert life.planted is not None
    kind, name = life.planted
    seen = [event.activity for event in found.mapped()[0].cases().get(life.code, [])]
    if kind == "many_linked":
        return bool(seen)
    if kind in ("skipped", "moved"):
        return len(seen) == len(life.steps)
    return seen.count(name) > (kind == "repeated")


def one_log(job: tuple[int, bool]) -> dict[str, Any]:
    prepared, lives = generated(job[0], planted=job[1])
    began = time.monotonic()
    answer: Anomalies = anomalies(prepared, closed_by=(lives[0].steps[-1].name,))
    seconds = time.monotonic() - began
    planted = {life.code: life.planted for life in lives if life.planted and shows(life, prepared)}
    hidden = {life.code for life in lives if life.planted} - set(planted)
    found = {one.object: one.reasons[0] for one in answer.found if one.object not in hidden}
    right = set(found) & set(planted)
    named = [one for one in right if found[one].kind in KINDS[planted[one][0]] and planted[one][1] in (found[one].name, found[one].other)]
    wrong = Counter((planted[one][0], found[one].kind) for one in right if one not in named)
    return {
        "seed": job[0], "objects": answer.objects, "planted": len(planted), "found": len(found), "right": len(right), "named": len(named),
        "f": 2 * len(right) / (len(planted) + len(found)) if planted or found else 1.0, "seconds": seconds,
        "missed": Counter(kind for one, (kind, _) in planted.items() if one not in found), "kinds": Counter(kind for kind, _ in planted.values()),
        "false": Counter(reason.kind for one, reason in found.items() if one not in planted), "wrong": wrong,
    }


def total(rows: Sequence[dict[str, Any]], name: str) -> dict[str, int]:
    return {str(key): count for key, count in sorted(sum((row[name] for row in rows), Counter()).items(), key=str)}


def planted() -> dict[str, Any]:
    rows = every(one_log, [(seed, True) for seed in range(120)])
    kinds, missed = total(rows, "kinds"), total(rows, "missed")
    print("motivo sbagliato", total(rows, "wrong"), "f minimo", sorted(round(row["f"], 2) for row in rows)[:8])
    return {
        "logs": len(rows), "f": round(fmean(row["f"] for row in rows), 3), "named": round(sum(row["named"] for row in rows) / sum(row["right"] for row in rows), 3),
        "recall": {kind: round(1 - missed.get(kind, 0) / count, 3) for kind, count in kinds.items()}, "false": total(rows, "false"),
        "objects": sum(row["objects"] for row in rows), "slowest": round(max(row["seconds"] for row in rows), 1),
    }


def clean() -> dict[str, Any]:
    rows = every(one_log, [(seed, False) for seed in range(1000, 1200)])
    return {
        "logs": len(rows), "objects": sum(row["objects"] for row in rows), "flagged": sum(row["found"] for row in rows),
        "share": round(sum(row["found"] for row in rows) / sum(row["objects"] for row in rows), 4),
        "worst": round(max(row["found"] / row["objects"] for row in rows), 4), "why": total(rows, "false"),
    }


# --------------------------------------------------------------------------- #
# Esiti che non dipendono da nulla, o da una cosa sola
# --------------------------------------------------------------------------- #

LIMIT = 10 * _DAY


def orders(seed: int, cause: str | None) -> Prepared:
    """Ordini con otto colonne, quattro attivita' facoltative e sei persone. La causa vera aggiunge giorni prima del limite.

    ``column``: la causa e' «Fornitore = estero», e «Magazzino = nord» la accompagna soltanto. ``activity``: la causa e'
    l'attivita' «Verifica», e «Avviso», che la segue, la accompagna soltanto. In tutti e due «Reclamo» arriva dopo il limite.
    Senza causa non c'e' nemmeno il reclamo: chi lo gestisce sarebbe associato davvero al ritardo.
    """
    draw = random.Random(seed)
    count = draw.choice((600, 1000, 1600))
    follows, delay = draw.uniform(0.6, 0.85), draw.uniform(5, 9)
    lines = ["caso;attività;fine;persona;fornitore;magazzino;canale;priorità;paese;linea;importo;peso"]
    for number, start in enumerate(arrivals(draw, count, 200)):
        foreign = draw.random() < 0.3
        north = draw.random() < (follows if foreign else 1 - follows) if cause == "column" else draw.random() < 0.4
        checked = draw.random() < 0.3
        warned = draw.random() < (follows if checked else 1 - follows) if cause == "activity" else draw.random() < 0.3
        rest = [draw.choice(values) for values in (("web", "negozio", "telefono"), ("alta", "bassa"), ("IT", "FR", "DE", "ES", "PT"), ("A", "B", "C", "D"))]
        described = ";".join(["estero" if foreign else "locale", "nord" if north else "sud", *rest, f"{draw.lognormvariate(6, 1):.2f}", f"{draw.uniform(1, 90):.1f}"])
        steps = [("Ordina", 0.0), ("Verifica", 0.5) if checked else None, ("Avviso", 0.5) if warned else None, ("Prepara", 1.0)]
        steps += [(name, 0.4) if draw.random() < 0.4 else None for name in ("Foto", "Etichetta")]
        slow = cause == "column" and foreign or cause == "activity" and checked
        days, late = 0.0, draw.lognormvariate(1.7, 0.5) + (delay if slow else 0.0)
        told = []
        for step in steps:
            if step is not None:
                days += step[1] * draw.random()
                told.append((step[0], days))
        told.append(("Consegna", days + late))
        if cause and days + late > LIMIT / _DAY and draw.random() < 0.6:
            told.append(("Reclamo", LIMIT / _DAY + 0.1 + draw.random()))
        for name, at in sorted(told, key=lambda one: one[1]):
            lines.append(f"c{number:05d};{name};{datetime.fromtimestamp(start + at * _DAY, UTC):%Y-%m-%d %H:%M:%S};p{draw.randrange(6)};{described}")
    table = read_table("log.csv", "\n".join(lines).encode())
    mapping = ColumnMapping.model_validate({
        "case_id": ["caso"], "activity": ["attività"], "end": "fine", "resource": "persona", "timestamps": {"timezone": "UTC"},
    })
    return Prepared(table, mapping, *apply_mapping(table, mapping))


#: La causa vera e quella che la accompagna soltanto.
TRUE = {"column": (("value", "fornitore", "estero"), ("value", "magazzino", "nord")), "activity": (("activity", "Verifica", ""), ("activity", "Avviso", ""))}


def one_outcome(job: tuple[int, str | None]) -> dict[str, Any]:
    seed, cause = job
    found = associations(orders(seed, cause), outcome=Outcome("duration", seconds=LIMIT), closed_by=("Consegna",))
    roles = {(one.factor.kind, one.factor.name, one.factor.value): one for one in found.found}
    complaint = roles.pop(("activity", "Reclamo", ""), None)
    result: dict[str, Any] = {"cause": cause, "after": complaint is not None and complaint.role == "after", "declared": len(roles)}
    if cause is not None:
        cause_key, friend_key = TRUE[cause]
        true, friend = roles.pop(cause_key, None), roles.pop(friend_key, None)
        result |= {
            "kept": true is not None and true.role == "possible", "friend": friend.role if friend else "not_associated",
            "by": bool(friend and friend.other and (friend.other.kind, friend.other.name, friend.other.value) == cause_key),
            "others": Counter(one.role for one in roles.values()),
        }
    return result


def nothing() -> dict[str, Any]:
    rows = every(one_outcome, [(seed, None) for seed in range(240)])
    return {"logs": len(rows), "with_false": sum(row["declared"] > 0 for row in rows)}


def causes() -> dict[str, Any]:
    rows = every(one_outcome, [(seed, cause) for cause in TRUE for seed in range(120)])
    return {
        cause: {
            "logs": len(mine), "kept": sum(row["kept"] for row in mine), "friend": dict(Counter(row["friend"] for row in mine)),
            "by_the_cause": sum(row["by"] for row in mine), "after": sum(row["after"] for row in mine), "others": dict(sum((row["others"] for row in mine), Counter())),
        }
        for cause in TRUE for mine in [[row for row in rows if row["cause"] == cause]]
    }


MODES: dict[str, Callable[[], dict[str, Any]]] = {"planted": planted, "clean": clean, "nothing": nothing, "causes": causes}


def main() -> None:
    reader = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    reader.add_argument("mode", choices=MODES)
    reader.add_argument("--write", action="store_true")
    chosen = reader.parse_args()
    began = time.monotonic()
    result = MODES[chosen.mode]()
    print(json.dumps(result, ensure_ascii=False), f"in {time.monotonic() - began:.0f} s")
    if chosen.write:
        kept = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {}
        RESULT.write_text(json.dumps(kept | {chosen.mode: result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
