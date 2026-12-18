"""GT-01: costruisce il benchmark con verita' nota e congela per hash le aziende di validazione finale.

    uv run python tests/simulation/benchmark/ground_truth/build.py dev      # aziende di sviluppo + manifest.json
    uv run python tests/simulation/benchmark/ground_truth/build.py final    # aziende finali + protocol/gt01.lock.json

Ogni azienda finisce nella cache dei dataset (``<cache>/gt01-<split>/<id>/``, mai nel repository):

- ``<id>.as_is.csv.gz``: il log As-Is come lo vede DeliR (eventi persi, rumore, finestra);
- ``<id>.brief.json``: quello che il consulente sa: settore, fonti dichiarate, interventi a parole;
- ``<id>.truth.json``: la verita' nascosta: modello completo, KPI veri per seme, effetto di ogni intervento;
- ``<id>.truth_events.csv.gz``: ogni evento vero con le cause dell'attesa (Kronos) o la qualita' vera.

Le aziende di sviluppo si guardano liberamente. Quelle finali si congelano qui, prima di qualsiasi
misura, nel lucchetto ``protocol/gt01.lock.json``: la guardia di ``protocol.py`` chiude la loro
cartella finche' non si entra in ``protocol.final_evaluation`` con l'impronta scritta in PROTOCOL.md.
Il lucchetto non si riscrive: cambiare le aziende finali e' una decisione di Sohayb, scritta in
LOG.md, e richiede ``--refreeze``.
"""

from __future__ import annotations

import argparse
import dataclasses
import gzip
import hashlib
import json
import os
import platform
import sys
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from scripts import fetch_datasets
from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.ground_truth import declare_adapter, observe, sample, simbank_adapter
from tests.simulation.benchmark.ground_truth.company import DIMENSIONS, START, WEEK, Company
from tests.simulation.benchmark.ground_truth.truth import truth

HERE = Path(__file__).resolve().parent
MANIFEST_PATH = HERE / "manifest.json"
LOCK_PATH = protocol.LOCK_GT_PATH
FROZEN_ON = "2026-12-18"

MASTER_SEED = 20261218
TRUTH_SEEDS = (1, 2, 3, 4, 5)
BANK_CASES = 5000
# Aziende per split e generatore: almeno 50 aziende x 3 interventi in tutto (meta GT-01).
COUNTS = {"dev": {"simpy": 30, "declare": 5}, "final": {"simpy": 20, "declare": 3}}
SPLITS = tuple(COUNTS)


def split_dir(split: str) -> Path:
    return fetch_datasets.cache_dir() / f"gt01-{split}"


# --------------------------------------------------------------------------- scrittura riproducibile


def _plain(value: object) -> object:
    """Dataclass, tuple e dict in JSON; i nodi del processo tengono il loro tipo."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
        return {"type": type(value).__name__, **fields}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, float):
        return round(value, 9)
    return value


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(_plain(payload), ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _write_csv_gz(path: Path, header: Iterable[str], rows: Iterable[Iterable[object]]) -> None:
    lines = [",".join(header)] + [",".join("" if v is None else str(v) for v in row) for row in rows]
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
        handle.write(("\n".join(lines) + "\n").encode("utf-8"))


# --------------------------------------------------------------------------- un'azienda


def _brief(company: Company, generator: str) -> dict[str, object]:
    return {
        "id": company.id,
        "generator": generator,
        "sector": company.sector,
        "log": f"{company.id}.as_is.csv.gz",
        "log_columns": list(observe.COLUMNS),
        "start": START,
        "weeks": round(company.horizon / WEEK),
        "declared_sources": company.declared,
        "interventions": [{"id": i.id, "kind": i.kind, "description": i.description} for i in company.interventions],
    }


def _build_process_company(company: Company, generator: str, folder: Path) -> dict[str, object]:
    found, first = truth(company, TRUTH_SEEDS)
    folder.mkdir(parents=True, exist_ok=True)
    observe.write_observed(folder / f"{company.id}.as_is.csv.gz", observe.observed(company, first))
    observe.write_truth_events(folder / f"{company.id}.truth_events.csv.gz", company, first)
    _write_json(folder / f"{company.id}.brief.json", _brief(company, generator))
    _write_json(folder / f"{company.id}.truth.json", {
        "company": company, "seeds": found.seeds, "as_is": found.as_is, "effects": found.effects,
        "observed_run_seed": TRUTH_SEEDS[0],
    })
    return {"id": company.id, "generator": generator, "sector": company.sector, "variants": company.variants,
            "interventions": [i.kind for i in company.interventions]}


def _build_bank_company(company: simbank_adapter.BankCompany, folder: Path) -> dict[str, object]:
    as_is, effects, cases = simbank_adapter.effects(company)
    folder.mkdir(parents=True, exist_ok=True)
    header = ("case_id", "timestamp", *simbank_adapter.OBSERVED_COLUMNS)
    _write_csv_gz(folder / f"{company.id}.as_is.csv.gz", header, simbank_adapter.observed_rows(company, cases))
    keys = sorted({k for events in cases for event in events for k in event})
    truth_rows = ((f"{company.id}-{n:05d}", *(event.get(k) for k in keys)) for n, events in enumerate(cases) for event in events)
    _write_csv_gz(folder / f"{company.id}.truth_events.csv.gz", ("case_id", *keys), truth_rows)
    _write_json(folder / f"{company.id}.brief.json", {
        "id": company.id, "generator": "simbank", "sector": "banca", "log": f"{company.id}.as_is.csv.gz",
        "log_columns": list(header), "decision": company.decision,
        "interventions": [{"id": p.id, "kind": "policy", "description": p.description} for p in company.policies[1:]],
        "as_is_policy": company.policies[0].description,
    })
    _write_json(folder / f"{company.id}.truth.json", {"company": company, "as_is": as_is, "effects": effects})
    return {"id": company.id, "generator": "simbank", "sector": "banca", "decision": company.decision,
            "interventions": ["policy"] * (len(company.policies) - 1)}


def _job(split: str, generator: str, index: int) -> dict[str, object]:
    """Un'azienda, ricostruita dal seme nel processo che la genera (niente oggetti fra processi)."""
    folder_root = split_dir(split)
    if generator == "simbank":
        company = simbank_adapter.companies(split, MASTER_SEED, BANK_CASES)[index]
        entry = _build_bank_company(company, folder_root / company.id)
    else:
        company_id, variants = sample.plan(split, COUNTS[split][generator], MASTER_SEED, generator=generator)[index]
        made = sample.company(company_id, variants, MASTER_SEED)
        entry = _build_process_company(made, generator, folder_root / made.id)
    folder = folder_root / str(entry["id"])
    entry["files"] = {path.name: _file_record(path) for path in sorted(folder.iterdir())}
    return entry


def _file_record(path: Path) -> dict[str, object]:
    with path.open("rb") as handle:
        digest = protocol.sha256_stream(handle)
    return {"sha256": digest, "bytes": path.stat().st_size}


def jobs(split: str) -> list[tuple[str, str, int]]:
    planned = [(split, generator, i) for generator, count in COUNTS[split].items() for i in range(count)]
    return planned + [(split, "simbank", i) for i in range(len(simbank_adapter.POLICIES))]


def uncovered(split: str) -> dict[str, list[str]]:
    """Le varianti delle 8 dimensioni che nessuna azienda dello split copre; vuoto se le copre tutte."""
    seen: dict[str, set[str]] = {d: set() for d in DIMENSIONS}
    for generator, count in COUNTS[split].items():
        for _, variants in sample.plan(split, count, MASTER_SEED, generator=generator):
            for dimension, variant in variants.items():
                seen[dimension].add(variant)
    return {d: sorted(set(v) - seen[d]) for d, v in DIMENSIONS.items() if set(v) - seen[d]}


def build(split: str, workers: int) -> list[dict[str, object]]:
    if not declare_adapter.available() or not simbank_adapter.available():
        raise SystemExit("servono MINERful e SimBank: scripts/fetch_datasets.py fetch declare-log-generator simbank")
    if missing := uncovered(split):
        raise SystemExit(f"lo split {split} non copre le varianti {missing}")
    declare_adapter.classpath()  # una compilazione sola, prima dei processi
    planned = jobs(split)
    initializer = (protocol.freezing, (LOCK_PATH,)) if split == SPLITS[1] else (None, ())
    with ProcessPoolExecutor(max_workers=workers, initializer=initializer[0], initargs=initializer[1]) as pool:
        entries = list(pool.map(_job, *zip(*planned, strict=True)))
    return sorted(entries, key=lambda e: str(e["id"]))


# --------------------------------------------------------------------------- manifest e lucchetto


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generators() -> dict[str, str]:
    """Versioni di quello che genera la verita': chi ricostruisce deve usare le stesse."""
    from importlib.metadata import version

    jar = declare_adapter.minerful_dir() / "MINERful.jar"
    simbank = fetch_datasets.cache_dir() / "simbank" / "SimBank" / "simulation.py"
    return {
        "python": platform.python_version(),
        "simpy": version("simpy"),
        "minerful_jar_sha256": _sha256_file(jar) if jar.is_file() else "assente",
        "xeger_java_sha256": _sha256_file(declare_adapter.XEGER_SOURCE),
        "simbank_simulation_sha256": _sha256_file(simbank) if simbank.is_file() else "assente",
    }


def manifest(entries: list[dict[str, object]]) -> dict[str, object]:
    return {
        "point": "GT-01, docs/vpt/PLAN.md",
        "master_seed": MASTER_SEED,
        "truth_seeds": list(TRUTH_SEEDS),
        "bank_cases": BANK_CASES,
        "counts": {split: {**COUNTS[split], "simbank": len(simbank_adapter.POLICIES)} for split in SPLITS},
        "generators": generators(),
        "cache": "<cache dei dataset>/gt01-dev/<id>/",
        "final": f"congelate in {LOCK_PATH.relative_to(protocol.ROOT).as_posix()}, mai lette in sviluppo",
        "dev": entries,
    }


def lock(entries: list[dict[str, object]]) -> dict[str, object]:
    dataset = f"gt01-{SPLITS[1]}"
    holdouts = [{
        "id": entry["id"],
        "title": f"Azienda sintetica GT-01 ({entry['generator']})",
        "category": protocol.SYNTHETIC,
        "dataset": dataset,
        "closes_dataset": True,
        "organization": "azienda sintetica generata da GT-01 (nessuna organizzazione reale)",
        "independent_because": "estratta con lo stesso seme maestro ma da flussi casuali propri dello split finale",
        "split": "log As-Is osservato; la verita' (To-Be, cause delle attese) solo in valutazione finale",
        "names": [entry["id"]],
        "license": "generato da DeliR (stesse licenze dei generatori, LICENSES.md)",
        "source": "tests/simulation/benchmark/ground_truth/build.py",
        "files": [{"path": f"{entry['id']}/{name}", **record} for name, record in entry["files"].items()],  # type: ignore[union-attr]
    } for entry in entries]
    return {
        "protocol": "GT-01, docs/vpt/PROTOCOL.md §13",
        "frozen_on": FROZEN_ON,
        "rule": (
            "Queste aziende non si leggono per sviluppare, scegliere modelli, iperparametri o componenti. "
            "Si aprono una volta, in protocol.final_evaluation(), a selezione congelata."
        ),
        "generators": generators(),
        "covers_every_variant": not uncovered(SPLITS[1]),
        "holdouts": holdouts,
        "containers": [],
    }


def _dump(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--refreeze", action="store_true", help="riscrive il lucchetto esistente (decisione di Sohayb)")
    args = parser.parse_args(argv)
    if args.split == "final" and LOCK_PATH.is_file() and not args.refreeze:
        raise SystemExit(f"{LOCK_PATH.name} esiste: le aziende finali sono congelate (--refreeze per cambiarle)")
    if args.split == SPLITS[1]:
        protocol.freezing(LOCK_PATH)
    entries = build(args.split, args.workers)
    if args.split == "dev":
        _dump(MANIFEST_PATH, manifest(entries))
        print(f"{len(entries)} aziende di sviluppo in {split_dir('dev')}; manifest in {MANIFEST_PATH.name}")
        return 0
    _dump(LOCK_PATH, lock(entries))
    print(f"{len(entries)} aziende finali congelate; impronta del lucchetto: {protocol.lock_digest(LOCK_PATH)}")
    print("scrivila in docs/vpt/PROTOCOL.md §13")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
