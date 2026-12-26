"""Anomalie inserite in un log e ritrovate: quante, con quale motivo, e quanti oggetti normali si segnalano per sbaglio.

    .venv/bin/python -m scripts.anomaly_reference planted [--write]
    .venv/bin/python -m scripts.anomaly_reference clean [--write]
    .venv/bin/python -m scripts.anomaly_reference real [--write]

Che cosa si accompagna a un esito, su log in cui non dipende da nulla (``nothing``) o da una cosa sola, con altre che la
accompagnano soltanto (``causes``):

    .venv/bin/python -m scripts.anomaly_reference nothing [--write]
    .venv/bin/python -m scripts.anomaly_reference causes [--write]

I numeri di ogni associazione rifatti in SQL, dal file originale (BPI 2017) e da 60 log generati:

    .venv/bin/python -m scripts.anomaly_reference counts [--write]

Le soglie si scelgono con ``--first 0``; il risultato scritto viene da semi mai guardati prima.
Risultati in ``docs/vpt/bench-oc/anomalies.json``: solo conteggi.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import re
import sqlite3
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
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
from backend.eventlog.object_rules import Views  # noqa: E402
from backend.eventlog.readers import read_table  # noqa: E402
from backend.eventlog.workbench import Prepared  # noqa: E402
from scripts.change_reference import PERFORMANCE, arrivals, every  # noqa: E402
from scripts.fetch_datasets import dataset_path, load_manifest  # noqa: E402

RESULT = ROOT / "docs" / "vpt" / "bench-oc" / "anomalies.json"
_DAY = 86_400.0
#: Il primo seme dei log generati.
FIRST = 0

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
    rows = every(one_log, [(seed, True) for seed in range(FIRST, FIRST + 120)])
    kinds, missed = total(rows, "kinds"), total(rows, "missed")
    print("motivo sbagliato", total(rows, "wrong"), "f minimo", sorted(round(row["f"], 2) for row in rows)[:8])
    return {
        "logs": len(rows), "f": round(fmean(row["f"] for row in rows), 3), "named": round(sum(row["named"] for row in rows) / sum(row["right"] for row in rows), 3),
        "recall": {kind: round(1 - missed.get(kind, 0) / count, 3) for kind, count in kinds.items()}, "false": total(rows, "false"),
        "objects": sum(row["objects"] for row in rows), "slowest": round(max(row["seconds"] for row in rows), 1),
    }


def clean() -> dict[str, Any]:
    rows = every(one_log, [(seed, False) for seed in range(FIRST + 1000, FIRST + 1200)])
    return {
        "logs": len(rows), "objects": sum(row["objects"] for row in rows), "flagged": sum(row["found"] for row in rows),
        "share": round(sum(row["found"] for row in rows) / sum(row["objects"] for row in rows), 4),
        "worst": round(max(row["found"] / row["objects"] for row in rows), 4), "why": total(rows, "false"),
    }


# --------------------------------------------------------------------------- #
# Log pubblici, com'erano e con anomalie inserite
# --------------------------------------------------------------------------- #

#: Un evento di un log vero: attivita', quando finisce, chi l'ha svolta.
Told = tuple[str, float, str]
REAL = {"order-management": 2000, "procure-to-pay": 2000, "bpic2017": 6000}


def told_lives(name: str) -> dict[str, list[Told]]:
    item = next(one for one in json.loads(PERFORMANCE.read_text(encoding="utf-8"))["logs"] if one["name"] == name)
    path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
    content = path.read_bytes()
    table = read_table(path.name.removesuffix(".gz"), gzip.decompress(content) if path.suffix == ".gz" else content)
    mapping = ColumnMapping.model_validate(item["mapping"])
    cases = apply_mapping(table, mapping)[0].cases()
    chosen = random.Random(1).sample(sorted(cases), min(REAL[name], len(cases)))
    return {one: [(event.activity, event.end.timestamp(), event.resource or "") for event in cases[one]] for one in chosen}


def as_log(lives: dict[str, list[Told]]) -> Prepared:
    lines = ["caso;attività;fine;persona"]
    lines += [f"{one};{name};{datetime.fromtimestamp(at, UTC):%Y-%m-%d %H:%M:%S};{who}" for one, events in lives.items() for name, at, who in events]
    table = read_table("log.csv", "\n".join(lines).encode())
    mapping = ColumnMapping.model_validate({
        "case_id": ["caso"], "activity": ["attività"], "end": "fine", "resource": "persona", "timestamps": {"timezone": "UTC"},
    })
    return Prepared(table, mapping, *apply_mapping(table, mapping))


class Spoiler:
    """Rovina qualche oggetto di un log vero, con cio' che in quel log non succede mai o quasi: lo dicono i suoi conti."""

    def __init__(self, lives: dict[str, list[Told]], draw: random.Random) -> None:
        self.draw = draw
        times = {one: Counter(name for name, _, _ in events) for one, events in lives.items()}
        count, held = len(lives), Counter(name for found in times.values() for name in found)
        again = Counter(name for found in times.values() for name, seen in found.items() if seen > 1)
        self.last = Counter(events[-1][0] for events in lives.values()).most_common(1)[0][0]
        #: Sempre presenti, e mai ripetute.
        self.always = {name for name, seen in held.items() if seen >= count * 0.995} - {self.last}
        self.once = {name for name, seen in held.items() if again[name] <= seen * 0.002} - {self.last}
        self.longest: dict[str, float] = {}
        first: Counter[tuple[str, str]] = Counter()
        for events in lives.values():
            place = {name: at for at, (name, _, _) in reversed(list(enumerate(events)))}
            sure = sorted(self.always & set(place), key=lambda name: place[name])
            first.update((one, two) for at, one in enumerate(sure) for two in sure[at + 1:])
            for (_, before, _), (name, after, _) in pairwise(events):
                self.longest[name] = max(self.longest.get(name, 0.0), after - before)
        self.ordered = [(one, two) for (one, two), seen in first.items() if first[two, one] <= seen * 0.002]
        self.does = Counter((who, name) for events in lives.values() for name, _, who in events if who)
        self.works = Counter(who for events in lives.values() for _, _, who in events if who)

    def spoil(self, events: list[Told], kind: str) -> list[Told] | None:
        """``None`` se su questo oggetto quella specie non si puo' inserire."""
        draw, names = self.draw, [name for name, _, _ in events]
        if kind == "foreign":
            at = draw.randint(1, len(events) - 1)
            return [*events[:at], (draw.choice(("Estranea 1", "Estranea 2", "Estranea 3")), events[at - 1][1], events[at - 1][2]), *events[at:]]
        if kind == "skipped":
            # Chi non ha concluso non ha saltato niente: puo' ancora farla.
            allowed = [name for name in self.always if name in names[1:]] if self.last in names else []
            gone = draw.choice(allowed) if allowed else None
            return [event for event in events if event[0] != gone] if gone else None
        if kind == "repeated":
            allowed = [at for at, name in enumerate(names[:-1]) if name in self.once]
            if not allowed:
                return None
            name, _, who = events[draw.choice(allowed)]
            return [*events[:-1], (name, events[-2][1], who), events[-1]]
        if kind == "moved":
            allowed = [(one, two) for one, two in self.ordered if one in names and two in names]
            if not allowed:
                return None
            one, two = draw.choice(allowed)
            here, there = names.index(one), names.index(two)
            moved = [event for at, event in enumerate(events) if at != there]
            return [*moved[:here], (two, events[here][1] - 1, events[there][2]), *moved[here:]]
        if kind == "slow":
            at = draw.randint(1, len(events) - 1)
            extra = self.longest[names[at]] * 2
            return [*events[:at], *((name, when + extra, who) for name, when, who in events[at:])]
        people = [who for who, count in self.works.items() if count >= 300]
        allowed_people = [(at, who) for at, name in enumerate(names) for who in people if not self.does[who, name]]
        if not allowed_people:
            return None
        at, who = draw.choice(allowed_people)
        return [*events[:at], (events[at][0], events[at][1], who), *events[at + 1:]]


def one_real(job: tuple[str, int]) -> dict[str, Any]:
    name, seed = job
    lives, draw = told_lives(name), random.Random(seed)
    before = anomalies(as_log(lives))
    already = {one.object for one in before.found}
    spoiler, planted = Spoiler(lives, draw), dict[str, str]()
    for one in draw.sample([one for one in lives if one not in already and len(lives[one]) > 3], int(len(lives) * 0.05)):
        for kind in draw.sample(REAL_KINDS, len(REAL_KINDS)):
            spoiled = spoiler.spoil(lives[one], kind)
            if spoiled is not None:
                lives[one], planted[one] = spoiled, kind
                break
    found = {one.object: one.reasons[0].kind for one in anomalies(as_log(lives), closed_by=before.closed_by).found}
    kinds, hit = Counter(planted.values()), Counter(kind for one, kind in planted.items() if one in found)
    named = sum(found.get(one) in KINDS[kind] for one, kind in planted.items())
    return {
        "objects": len(lives), "already": len(already), "why": dict(Counter(one.reasons[0].kind for one in before.found)), "planted": len(planted),
        "found": hit.total(), "share": round(hit.total() / len(planted), 3), "named": named, "by_kind": {kind: f"{hit[kind]}/{count}" for kind, count in sorted(kinds.items())},
    }


REAL_KINDS = ("skipped", "foreign", "repeated", "moved", "slow", "wrong_performer")


def real() -> dict[str, Any]:
    return dict(zip(REAL, every(one_real, [(name, FIRST + 5) for name in REAL]), strict=True))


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
    rows = every(one_outcome, [(seed, None) for seed in range(FIRST, FIRST + 240)])
    return {"logs": len(rows), "with_false": sum(row["declared"] > 0 for row in rows)}


def causes() -> dict[str, Any]:
    rows = every(one_outcome, [(seed, cause) for cause in TRUE for seed in range(FIRST, FIRST + 120)])
    return {
        cause: {
            "logs": len(mine), "kept": sum(row["kept"] for row in mine), "friend": dict(Counter(row["friend"] for row in mine)),
            "by_the_cause": sum(row["by"] for row in mine), "after": sum(row["after"] for row in mine), "others": dict(sum((row["others"] for row in mine), Counter())),
        }
        for cause in TRUE for mine in [[row for row in rows if row["cause"] == cause]]
    }


# --------------------------------------------------------------------------- #
# Gli stessi numeri in SQL
# --------------------------------------------------------------------------- #

JUDGED = """
CREATE TABLE judged AS
SELECT object, CASE WHEN closed IS NULL THEN 1 ELSE closed > begin + :limit END AS late FROM (
  SELECT object, MIN(end) AS begin, MIN(CASE WHEN activity = :closing THEN end END) AS closed FROM told GROUP BY object
) WHERE object NOT IN (SELECT object FROM cut) AND (closed IS NOT NULL OR begin + :limit < :over)
"""
HAVING = """
SELECT kind, name, value, COUNT(*), SUM(late) FROM (
  SELECT DISTINCT 'activity' AS kind, activity AS name, '' AS value, object FROM told
  UNION ALL SELECT 'repeat', activity, '', object FROM told GROUP BY activity, object HAVING COUNT(*) > 1
  UNION ALL SELECT DISTINCT 'performer', who, '', object FROM told
  UNION ALL SELECT DISTINCT 'value', name, value, object FROM trait
) JOIN judged USING (object) GROUP BY kind, name, value
"""


def counts_again(base: sqlite3.Connection, prepared: Prepared, seconds: float, closing: str) -> tuple[int, int]:
    """Quanti numeri si confrontano e quanti sono diversi. Quali oggetti sono tagliati all'inizio lo dice DeliR."""
    view = Views(prepared, (closing,), {}).of(prepared.mapped()[1].case_type())
    assert view is not None and view.log_end is not None
    base.execute("CREATE TABLE cut (object TEXT)")
    base.executemany("INSERT INTO cut VALUES (?)", [(one,) for one in view.cut_at_start])
    base.execute(JUDGED.replace(":limit", str(seconds)).replace(":over", str(view.log_end.timestamp())), {"closing": closing})
    theirs = {tuple(row[:3]): (row[3], row[4]) for row in base.execute(HAVING)}
    whole = base.execute("SELECT COUNT(*), SUM(late) FROM judged").fetchone()
    found = associations(prepared, outcome=Outcome("duration", seconds=seconds), closed_by=(closing,))
    pairs = [((found.objects, found.with_outcome), tuple(whole))]
    traits = {name for (name,) in base.execute("SELECT DISTINCT name FROM trait")}
    for one in found.found:
        for factor in (one.factor, *one.same):
            if factor.kind in ("activity", "repeat", "performer") or factor.kind == "value" and factor.name in traits:
                there = theirs.get((factor.kind, factor.name, factor.value), (0, 0))
                pairs.append(((one.having, one.having_outcome, one.others, one.others_outcome), (*there, whole[0] - there[0], whole[1] - there[1])))
                gap = there[1] / max(1, there[0]) - (whole[1] - there[1]) / max(1, whole[0] - there[0])
                pairs.append(((round(one.difference, 9),), (round(gap, 9),)))
    return sum(len(mine) for mine, _ in pairs), sum(left != right for mine, other in pairs for left, right in zip(mine, other, strict=True))


def one_counted(seed: int) -> tuple[int, int]:
    prepared = orders(seed, ("column", "activity", None)[seed % 3])
    header, base = prepared.table.header, sqlite3.connect(":memory:")
    base.executescript("CREATE TABLE told (object TEXT, activity TEXT, end REAL, who TEXT); CREATE TABLE trait (object TEXT, name TEXT, value TEXT)")
    rows = [dict(zip(header, row, strict=True)) for row in prepared.table.rows]
    base.executemany("INSERT INTO told VALUES (?, ?, ?, ?)", [
        (row["caso"], row["attività"], datetime.fromisoformat(row["fine"]).replace(tzinfo=UTC).timestamp(), row["persona"]) for row in rows
    ])
    base.executemany("INSERT INTO trait VALUES (?, ?, ?)", {
        (row["caso"], name, row[name]) for row in rows for name in ("fornitore", "magazzino", "canale", "priorità", "paese", "linea")
    })
    return counts_again(base, prepared, LIMIT, "Consegna")


def counts() -> dict[str, Any]:
    from scripts.change_reference import _by_xes

    item = next(one for one in json.loads(PERFORMANCE.read_text(encoding="utf-8"))["logs"] if one["name"] == "bpic2017")
    path = dataset_path(load_manifest()[item["dataset"]]) / item["file"]
    base = sqlite3.connect(":memory:")
    base.executescript("CREATE TABLE event (id INTEGER PRIMARY KEY, activity TEXT, end REAL); CREATE TABLE touch (event INT, object TEXT); CREATE TABLE done (event INT, value TEXT);")
    _by_xes(base, path)
    base.executescript("""CREATE TABLE told AS SELECT touch.object, event.activity, event.end, done.value AS who FROM event
      JOIN touch ON touch.event = event.id LEFT JOIN done ON done.event = event.id; CREATE TABLE trait (object TEXT, name TEXT, value TEXT);""")
    content = gzip.decompress(path.read_bytes())
    for part in content.split(b"<trace>")[1:]:
        told = {key.decode(): value.decode() for key, value in re.findall(rb'key="([^"]*)" value="([^"]*)"', part[:part.index(b"<event>")])}
        base.executemany("INSERT INTO trait VALUES (?, ?, ?)", [(told["concept:name"], f"case:{name}", told[name]) for name in ("LoanGoal", "ApplicationType") if name in told])
    table = read_table(path.name.removesuffix(".gz"), content)
    mapping = ColumnMapping.model_validate(item["mapping"])
    numbers, different = counts_again(base, Prepared(table, mapping, *apply_mapping(table, mapping)), 30 * _DAY, "O_Accepted")
    made = every(one_counted, list(range(FIRST, FIRST + 60)))
    return {
        "bpic2017": {"numbers": numbers, "different": different}, "generated": {"logs": len(made), "numbers": sum(one for one, _ in made), "different": sum(two for _, two in made)},
    }


MODES: dict[str, Callable[[], dict[str, Any]]] = {"counts": counts, "real": real, "planted": planted, "clean": clean, "nothing": nothing, "causes": causes}


def main() -> None:
    reader = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    reader.add_argument("mode", choices=MODES)
    reader.add_argument("--write", action="store_true")
    reader.add_argument("--first", type=int, default=0)
    chosen = reader.parse_args()
    global FIRST
    FIRST = chosen.first
    began = time.monotonic()
    result = MODES[chosen.mode]() | {"first_seed": FIRST}
    print(json.dumps(result, ensure_ascii=False), f"in {time.monotonic() - began:.0f} s")
    if chosen.write:
        kept = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {}
        RESULT.write_text(json.dumps(kept | {chosen.mode: result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
