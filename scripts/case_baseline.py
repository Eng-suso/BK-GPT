"""Le risposte dei motori Case-Centric su un log, congelate: la base di confronto della migrazione Object-Centric.

Ogni motore di ``backend.eventlog`` risponde sullo stesso log con le stesse scelte, scritte in un file di
configurazione (`docs/vpt/bench-oc/*.json`): un altro processo e' un altro file. Si salvano l'impronta
della risposta intera e i suoi valori leggibili. Una milestone che promette la stessa risposta la rifa' qui:

    uv run python -m scripts.case_baseline freeze docs/vpt/bench-oc/bpic2017.json
    uv run python -m scripts.case_baseline check docs/vpt/bench-oc/bpic2017.json     # esce con 1 se cambia qualcosa

Il file del log si cerca nella cache dei dataset (`scripts/fetch_datasets.py`) e se ne controlla l'MD5.
La configurazione puo' dire anche che cosa contiene (``expected``, dalla scheda pubblicata del dataset) e
quanta memoria e quanti secondi si possono usare (``budget``): ``check`` esce con 1 anche se non tornano. I tempi
esatti sono di quella macchina e non si confrontano; con ``--workers`` maggiore di 1 i motori girano insieme e i
tempi di ognuno sono piu' alti.
"""

from __future__ import annotations

import argparse
import gc
import gzip
import hashlib
import json
import multiprocessing
import os
import platform
import resource
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Set
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, cast

from backend.eventlog import questions
from backend.eventlog.amounts import Tolerance
from backend.eventlog.compact import compacted
from backend.eventlog.bpmn_match import ModelElement
from backend.eventlog.documents import DocumentKind
from backend.eventlog.drawing import draw
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import stream_table
from backend.eventlog.reference import Reference, one_name
from backend.eventlog.rules import Rule
from backend.eventlog.workbench import Prepared
from backend.simulation.parameter_proposals import week_windows
from scripts.fetch_datasets import dataset_path, load_manifest, md5_of

ROOT = Path(__file__).resolve().parents[1]
#: Le liste piu' lunghe si salvano in parte: l'impronta copre comunque tutto.
SHOWN = 12
#: Due somme fatte in un altro ordine differiscono dopo la dodicesima cifra.
DIGITS = 10
ONE_CASE = "(un caso)"

Config = dict[str, Any]
Answer = dict[str, Any]


def plain(value: Any) -> Any:
    """Una risposta come JSON con un ordine solo, qualunque sia il suo tipo."""
    if is_dataclass(value) and not isinstance(value, type):
        return {one.name: plain(getattr(value, one.name)) for one in fields(value)}
    if isinstance(value, dict):
        return {_key(key): plain(item) for key, item in sorted(value.items(), key=lambda pair: _key(pair[0]))}
    if isinstance(value, set | frozenset):
        return sorted((plain(item) for item in value), key=_text)
    if isinstance(value, list | tuple):
        return [plain(item) for item in value]
    if isinstance(value, float):
        return float(f"{value:.{DIGITS}g}")
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, str | int | bool):
        return value
    raise TypeError(f"{type(value).__name__} non si puo' congelare")


def _key(key: Any) -> str:
    return key if isinstance(key, str) else _text(plain(key))


def _text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def shown(value: Any, cases: Set[str] = frozenset()) -> Any:
    """I valori leggibili. Il repository e' pubblico: di un singolo caso si dice solo che c'e'."""
    if isinstance(value, dict):
        if cases.intersection(item for item in value.values() if isinstance(item, str)):
            return ONE_CASE
        if len(value) == len(cases.intersection(value)) > 0:
            return f"{len(value)} casi"
        kept = {key: shown(item, cases) for key, item in list(value.items())[:SHOWN]}
        return kept | ({"…": len(value) - SHOWN} if len(value) > SHOWN else {})
    if isinstance(value, list):
        if value and isinstance(value[0], str) and value[0] in cases:
            return f"{len(value)} casi"
        return [shown(item, cases) for item in value[:SHOWN]] + ([f"… altri {len(value) - SHOWN}"] if len(value) > SHOWN else [])
    return ONE_CASE if isinstance(value, str) and value in cases else value


def frozen(answer: Any, cases: Set[str] = frozenset()) -> Answer:
    body = plain(answer)
    return {"sha256": hashlib.sha256(_text(body).encode()).hexdigest(), "values": shown(body, cases)}


# --------------------------------------------------------------------------- #
# I motori
# --------------------------------------------------------------------------- #


def _drawn(prepared: Prepared, config: Config) -> dict[str, Any]:
    """Il disegno di tutti i casi, il modello di cui e' una vista, e i casi reali confrontati con quello."""
    part = questions.cut_out(prepared, column=None, value=None, detail=config.get("detail", "balanced"))
    drawing = draw(part.sketch.block, name="base")
    names = Counter(event.activity for event in prepared.mapped()[0].events)
    matched = questions.analyze(prepared, elements=[ModelElement(e, n) for e, n in _tasks(drawing.xml)]).matches.mapping()
    choices = {"bpmn_xml": drawing.xml, "matches": {name: matched.get(name) for name in names}}
    model = questions.reference_model(prepared, matches=choices["matches"])
    known = Reference(model, one_name(choices["matches"]), drawing.xml)
    against = {"bpmn_xml": model.xml, "matches": known.matches(choices["matches"])}
    return {
        "steps": part.sketch.steps, "left_out": part.sketch.left_out, "block": part.sketch.block,
        "bpmn_sha256": hashlib.sha256(drawing.xml.encode()).hexdigest(),
        "on_drawing": questions.replay(prepared, **choices),
        "conformance": questions.replay(prepared, **against),
        "corrections": questions.count_corrections(
            prepared, **against, usual=questions.learn_habits(prepared, **against),
        ),
        "measured": questions.measure(prepared, **choices, roles={}, windows=week_windows(None)),
    }


def _tasks(xml: str) -> Iterable[tuple[str, str]]:
    from defusedxml import ElementTree

    for element in ElementTree.fromstring(xml).iter():
        if element.tag.rsplit("}", 1)[-1].lower().endswith("task") and element.get("name"):
            yield element.get("id", ""), element.get("name", "")


def _quality(prepared: Prepared) -> dict[str, Any]:
    """Il report di qualita'. Oggetti e ciclo di vita ci sono solo se il mapping li indica: vuoti non sono una risposta diversa."""
    found: dict[str, Any] = plain(prepared.quality)
    return {name: value for name, value in found.items() if value or name not in ("objects", "lifecycle")}


ENGINES: dict[str, Callable[[Prepared, Config], Any]] = {
    "mapping": lambda prepared, _: {"quality": _quality(prepared), "case_attributes": prepared.mapped()[0].case_attributes},
    "kpi": lambda prepared, _: questions.analyze(prepared, elements=[]).summary,
    "comparisons": lambda prepared, config: questions.compare(prepared, **config["comparisons"]),
    "timings": lambda prepared, config: questions.measure_times(prepared, **config["timings"]),
    "diagnostics": lambda prepared, config: questions.diagnose(prepared, **config["diagnostics"]),
    "documents": lambda prepared, config: questions.match_documents(
        prepared, **{**config["documents"], "kinds": [DocumentKind(**kind) for kind in config["documents"]["kinds"]],
                     "tolerance": Tolerance(**config["documents"].get("tolerance", {}))}
    ),
    "rules": lambda prepared, config: questions.check_rules(
        prepared, rules=[Rule(**rule) for rule in config["rules"]["rules"]], closed_by=config["rules"].get("closed_by", ()),
    ),
    "codes": lambda prepared, _: questions.read_codes(prepared),
    "groups": lambda prepared, config: questions.split_groups(prepared, **config["groups"]),
    "drawing": _drawn,
}


def engines_for(config: Config) -> list[str]:
    """I motori che la configurazione prevede: senza scelte, ``documents`` e simili non si provano."""
    chosen = {"comparisons", "timings", "diagnostics", "documents", "rules", "groups"}
    return [name for name in ENGINES if name not in chosen or name in config]


# --------------------------------------------------------------------------- #
# Una misura
# --------------------------------------------------------------------------- #

_prepared: Prepared | None = None
_config: Config = {}


def _answer(name: str) -> tuple[str, Answer, float]:
    assert _prepared is not None
    began = time.perf_counter()
    answer = ENGINES[name](_prepared, _config)
    seconds = time.perf_counter() - began
    return name, frozen(answer, frozenset(_prepared.mapped()[0].cases())), round(seconds, 2)


def log_file(config: Config) -> Path:
    entry = load_manifest()[config["dataset"]]
    path = dataset_path(entry) / config["file"]
    if not path.exists():
        raise SystemExit(f"manca {path}: uv run python scripts/fetch_datasets.py fetch {config['dataset']}")
    if md5_of(path) != config["md5"]:
        raise SystemExit(f"{path.name}: MD5 diverso da quello della configurazione")
    return path


def measure(config: Config, *, workers: int = 1) -> dict[str, Any]:
    global _prepared, _config
    path = log_file(config)
    seconds: dict[str, float] = {}
    began = time.perf_counter()
    # Come un caricamento: compresso senza perdere niente, e letto da li'.
    with gzip.open(path) if path.suffix == ".gz" else path.open("rb") as source:
        kept = compacted(cast(BinaryIO, source))
    seconds["compress"] = round(time.perf_counter() - began, 2)
    began = time.perf_counter()
    table = stream_table(path.name.removesuffix(".gz"), kept).table()
    seconds["read"] = round(time.perf_counter() - began, 2)
    began = time.perf_counter()
    mapping = ColumnMapping.model_validate(config["mapping"])
    log, quality = apply_mapping(table, mapping, source_name=path.name)
    log.cases()
    seconds["map"] = round(time.perf_counter() - began, 2)
    _prepared, _config = Prepared(table, mapping, log, quality), config

    names = engines_for(config)
    if workers == 1:
        found = [_answer(name) for name in names]
    else:
        # fork: i processi leggono lo stesso log senza copiarlo. Congelati, gli oggetti non si riscrivono.
        gc.collect()
        gc.freeze()
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
            found = list(pool.map(_answer, names))
    return {
        "answers": {name: answer for name, answer, _ in found},
        "file": {"bytes": kept.byte_size, "sha256": kept.content_hash, "stored_bytes": len(kept.data)},
        "content": {
            "rows": quality.rows_read, "events": quality.events, "cases": quality.cases,
            "activities": quality.activities, "resources": quality.resources,
        },
        "run": _about(workers) | {"seconds": seconds | {name: took for name, _, took in found}},
    }


def outside(config: Config, now: dict[str, Any]) -> list[str]:
    """Che cosa non torna con il contenuto pubblicato del dataset, o supera memoria e tempi ammessi."""
    budget, seconds = config.get("budget", {}), now["run"]["seconds"]
    found = [
        f"{name}: {now['content'][name]} invece di {wanted}"
        for name, wanted in config.get("expected", {}).items() if now["content"][name] != wanted
    ]
    if (peak := now["run"]["peak_mb"]) > budget.get("peak_mb", peak):
        found.append(f"memoria: {peak} MB, ammessi {budget['peak_mb']}")
    if (total := round(sum(seconds.values()))) > budget.get("seconds", total):
        found.append(f"tempo: {total} s, ammessi {budget['seconds']}")
    return found


def _about(workers: int) -> dict[str, Any]:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "engine_changes": bool(git("status", "--porcelain", "backend")),
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(), "machine": platform.machine(), "processors": os.cpu_count(), "workers": workers,
        "peak_mb": max(resource.getrusage(who).ru_maxrss for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) // 1024,
    }


def differences(before: dict[str, Answer], after: dict[str, Answer]) -> list[str]:
    """I motori che rispondono diversamente, con i valori leggibili che cambiano."""
    found = []
    for name in sorted(before.keys() | after.keys()):
        if name not in before or name not in after:
            found.append(f"{name}: c'e' solo {'prima' if name in before else 'ora'}")
        elif before[name]["sha256"] != after[name]["sha256"]:
            changed = list(_changed(before[name]["values"], after[name]["values"], name))
            found += changed[:SHOWN] or [f"{name}: cambia una parte non mostrata"]
    return found


def _changed(before: Any, after: Any, where: str) -> Iterable[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from _changed(before.get(key), after.get(key), f"{where}.{key}")
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for position, (one, other) in enumerate(zip(before, after, strict=True)):
            yield from _changed(one, other, f"{where}[{position}]")
    elif before != after:
        yield f"{where}: {before!r} -> {after!r}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("freeze", "check"))
    parser.add_argument("config", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    result = args.config.with_suffix(".result.json")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    now = measure(config, workers=args.workers)
    print(json.dumps(now["run"], ensure_ascii=False))
    wrong = outside(config, now)
    if args.command == "freeze":
        if wrong:
            raise SystemExit("\n".join(wrong))
        result.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    before = json.loads(result.read_text(encoding="utf-8"))
    changed = differences(before["answers"], now["answers"]) + wrong
    if before["file"] | {"stored_bytes": 0} != now["file"] | {"stored_bytes": 0}:
        changed.append("file: il contenuto letto non e' lo stesso")
    print("\n".join(changed) or f"{len(now['answers'])} motori: stesse risposte")
    return int(bool(changed))


if __name__ == "__main__":
    sys.exit(main())
