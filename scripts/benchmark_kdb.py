"""I giri del KDB: baseline pubblicate, motori congelati, tabelle.

    uv run python -m scripts.benchmark_kdb published-pet
    uv run python -m scripts.benchmark_kdb kourani-jobs /tmp/lavori.json
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 \
        python scripts/kdb_pm4py.py logs /tmp/lavori.json /tmp/misure.json
    uv run python -m scripts.benchmark_kdb kourani-report /tmp/misure.json

I risultati stanno in `docs/knowledge-discovery/results/`. Il protocollo e' in
`docs/knowledge-discovery/M1-PROTOCOLLO.md`: qui si esegue, non si decide.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.process_understanding import ProcessUnderstanding
from tests.evals.bef4llm import Model
from tests.evals.graph_metrics import compare, load_golden_cases, parse_bpmn
from tests.evals.kdb import corpus
from tests.evals.kdb.baselines import BASES, ENGINES, FROZEN, MILESTONES, compare_engines, headline, operations, outcome, scored
from tests.evals.kdb.diagnosis import evidence_kept, lost_activities, order_kept, proven_after, recognised, told_after
from tests.evals.kdb.engines import EXPERIMENTS, MINERS, Told, draw, mined, use_miner
from tests.evals.kdb.evaluate import Outcome, aggregate, score, told_order
from tests.evals.kdb.published import rescore
from tests.evals.kdb.quality import bpmn_quality
from tests.evals.kdb.reading import read_model
from tests.evals.kdb.scores import Counts

PLANS = corpus.ROOT / "tests" / "fixtures" / "extracted_plans"
RESULTS = corpus.ROOT / "docs" / "knowledge-discovery" / "results"
# Quota di etichette identiche parola per parola oltre la quale un modello umano e'
# la copia da cui PMo ha preso il riferimento. Fra le copie il minimo e' 0,45, fra gli altri il massimo 0,24.
COPIED_LABELS = 1 / 3
LOGS = "ground_truth/ground_truth_xes_one_trace_per_variant"


def _write(name: str, data: object) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"scritto {path.relative_to(corpus.ROOT)}")


def _commit(folder: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=folder, capture_output=True, text=True, check=True).stdout.strip()


def _pack(target: Path, files: dict[str, str]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as book:
        for name, text in files.items():
            # Data fissa: lo stesso giro produce lo stesso file.
            book.writestr(zipfile.ZipInfo(name), text, zipfile.ZIP_DEFLATED)


def freeze(args: argparse.Namespace) -> None:
    """Le corse finite (`live/`, `glossary/`, `promoai/` dentro la cartella) diventano gli archivi che le baseline leggono."""
    for kind in ("live", "glossary", "promoai"):
        files = {path.name: path.read_text(encoding="utf-8") for path in sorted((args.file / kind).glob("*.json"))}
        _pack(FROZEN / f"{kind}.zip", files)
        print(f"{kind}: {len(files)} esiti")


def published_pet(_: argparse.Namespace) -> None:
    """Le risposte pubblicate da Neuberger et al. ricontate da noi: tutti i 45 documenti, e solo A+B."""
    base = corpus.dataset_dir("llm-process-generation")
    lines = (base / "res/data/pet/all.new.jsonl").read_text(encoding="utf-8").splitlines()
    documents = {document["id"]: document for document in map(json.loads, lines)}
    open_ids = {item.id.removeprefix("pet:") for item in corpus.load("pet")}
    rows = []
    for task in ("pet-md", "pet-re"):
        for path in sorted((base / "res" / "answers").rglob(f"{task}/*.json")):
            meta = json.loads(path.read_text(encoding="utf-8"))[0]["meta"]
            counts = rescore(path, documents, task)
            rows.append(
                {
                    "task": task,
                    "model": meta["model"],
                    "shots": meta["num_shots"],
                    "file": path.relative_to(base).as_posix(),
                    "all": sum(counts.values(), Counts()).as_dict(),
                    "open_splits": sum((value for key, value in counts.items() if key in open_ids), Counts()).as_dict(),
                }
            )
    _write("published/pet.json", rows)


def _kourani_scores(base: Path) -> dict[str, dict[str, float]]:
    with (base / "results_benchmarking" / "quality_scores.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return {row[""]: {f"{n:02}": float(row[f"p{n}"]) for n in range(1, 21)} for row in rows}


def kourani_jobs(args: argparse.Namespace) -> None:
    """Un lavoro per ogni rete pubblicata, da misurare con PM4Py contro il log di verita'."""
    base = corpus.dataset_dir("kourani-llm-process-modeling")
    jobs = []
    for model in _kourani_scores(base):
        nets = base / ("ground_truth/ground_truth_pn" if model == "ground truth" else f"results_benchmarking/{model}/pn")
        for net in sorted(nets.glob("*.pnml")):
            jobs.append({"id": f"{model}/{net.stem}", "pnml": str(net), "log": str(base / LOGS / f"{net.stem}.xes")})
    args.file.write_text(json.dumps(jobs), encoding="utf-8")
    print(f"{len(jobs)} reti")


def kourani_report(args: argparse.Namespace) -> None:
    """I nostri numeri accanto a quelli pubblicati, processo per processo."""
    published = _kourani_scores(corpus.dataset_dir("kourani-llm-process-modeling"))
    measured = {row["id"]: row for row in map(json.loads, args.file.read_text(encoding="utf-8").splitlines())}
    open_ids = {item.id[-2:] for item in corpus.load("pmo") if item.domain == "kourani"}

    def mean(values: list[float]) -> float:
        return round(sum(values) / len(values), 4)

    rows = []
    for model, scores in published.items():
        found = {number: measured[key]["f"] for number in scores if (key := f"{model}/{number}") in measured}
        ours = {number: value for number, value in found.items() if value is not None}
        rows.append(
            {
                "model": model,
                "published": mean(list(scores.values())),
                "published_open_splits": mean([scores[number] for number in sorted(open_ids)]),
                "measured": mean(list(ours.values())) if ours else None,
                # Sulle sole reti misurate: il confronto giusto con `measured`.
                "published_same_nets": mean([scores[number] for number in ours]) if ours else None,
                "nets": len(ours),
                "over_limit": len(found) - len(ours),
                "within_0.005": sum(abs(ours[number] - scores[number]) <= 0.005 for number in ours),
                "per_process": {n: [round(scores[n], 4), round(ours[n], 4)] for n in ours if n in open_ids},
            }
        )
    _write("published/kourani.json", rows)


def previous_experiment(args: argparse.Namespace) -> None:
    """L'esperimento che ha aperto la roadmap: due processi, otto piani estratti, lo stesso compilatore."""
    cases = {case.case_id.split("_")[0]: case for case in load_golden_cases(corpus.ROOT / "tests" / "golden")}
    rows, drawings = [], {}
    for path in sorted(PLANS.glob("*.plan.json")):
        plan = ProcessUnderstanding.model_validate_json(path.read_text(encoding="utf-8"))
        xml = draw(plan, path.stem, args.engine)
        drawings[path.name.removesuffix(".plan.json") + ".bpmn"] = xml
        found = compare(parse_bpmn(xml), cases[path.name.split("_")[0]]).as_dict()
        quality = bpmn_quality(xml)
        rows.append(
            {
                "plan": path.name.removesuffix(".plan.json"),
                "steps_lost": told_order(plan.model_dump(mode="json"), read_model(xml))["steps_lost"],
                **{name: quality[name] for name in ("gateways", "gateways_1_1", "omg_valid", "sound")},
                **{name: value for name, value in found.items() if isinstance(value, (bool, float))},
            }
        )
    _write(f"previous/{args.engine}.json", rows)
    _pack(RESULTS / "previous" / f"{args.engine}.bpmn.zip", drawings)


def live(args: argparse.Namespace) -> None:
    """Il prodotto intero, dal vivo, su A e B: cio' che produce si congela in `file`."""
    from tests.evals.kdb.live import run_all

    run_all(args.datasets.split(","), args.file, args.workers)


def translate(args: argparse.Namespace) -> None:
    """Il glossario inglese degli esiti congelati in `file`."""
    from tests.evals.kdb.live import translate_all

    translate_all(args.file, args.workers)


def baselines(args: argparse.Namespace) -> None:
    """Un motore sugli esiti congelati, un dataset alla volta: tabella, un rapporto per processo, i BPMN."""
    for dataset in args.datasets.split(","):
        done = list(scored([dataset], args.engine))
        if not done:
            continue
        reports = [report for _, _, report in done]
        folder = f"baselines/{dataset}"
        table = {
            "engine": args.engine,
            "commit": _commit(corpus.ROOT),
            "miner": MINERS.get(args.engine),
            # Chiamate e mai tornate: non sono nella media, quindi si dichiarano.
            "missing": sorted({item.id for item in corpus.load(dataset)} - {instance.id for instance, _, _ in done}),
            "splits": sorted({instance.split for instance, _, _ in done}),
            "summary": aggregate(reports),
            "processes": [report.as_dict() for report in reports],
        }
        if args.engine == "B0":
            table["operations"] = operations(instance.id for instance, _, _ in done)
        _write(f"{folder}/{args.engine}.json", table)
        drawings = {f"{i.id.replace(':', '_')}.bpmn": found.xml for i, found, _ in done if found.xml}
        _pack(RESULTS / folder / f"{args.engine}.bpmn.zip", drawings)


def _exact_labels(model: Model) -> set[str]:
    return {" ".join(node.name.casefold().split()) for node in model.activities}


def human_ceiling(_: argparse.Namespace) -> None:
    """Quanto si somigliano due persone: i modelli umani di Mangler e Klievtsova contro il riferimento PMo.

    Il riferimento di PMo e' uno di quei modelli: si riconosce dalle etichette identiche e non si conta.
    """
    references = {item.family: item for item in corpus.load("pmo")}
    rows, reports, best, kept = [], [], [], 0
    for item in corpus.load("mangler"):
        reference = references.get(item.family)
        if reference is None:
            continue
        target = _exact_labels(read_model(reference.truth.bpmn or ""))
        found = []
        for drawn in item.truth.human_models:
            labels = _exact_labels(read_model(drawn.xml))
            if len(labels & target) > COPIED_LABELS * len(labels | target):
                kept += 1
                continue
            found.append((drawn, score(reference, Outcome(drawn.xml))))
        values = [headline(report.as_dict()) for _, report in found]
        names = sorted({name for value in values for name in value})
        rows.append(
            {
                "instance": reference.id,
                "family": item.family,
                "people": len(found),
                # Una persona tipica: la mediana, non la migliore.
                "median": {n: round(statistics.median(v[n] for v in values if n in v), 4) for n in names},
                "models": [{"model": d.name, "vote": d.quality, **headline(r.as_dict())} for d, r in found],
            }
        )
        reports += [report for _, report in found]
        if voted := [(drawn.quality, drawn.name, report) for drawn, report in found if drawn.quality is not None]:
            best.append(max(voted, key=lambda row: row[:2])[2])
    _write("published/persone.json", {"copies_excluded": kept, "summary": aggregate(reports), "best_voted": aggregate(best), "processes": rows})


def compare_baselines(_: argparse.Namespace) -> None:
    """Ogni tabella contro i termini di paragone (`BASES`), a coppie, sullo stesso processo."""
    table: dict[str, dict] = {}
    for folder in sorted((RESULTS / "baselines").iterdir()):
        rows = {
            engine: json.loads((folder / f"{engine}.json").read_text(encoding="utf-8"))["processes"]
            for engine in (*ENGINES, *MILESTONES)
            if (folder / f"{engine}.json").exists()
        }
        table[folder.name] = {
            f"{engine} - {base}": compare_engines(rows[base], rows[engine])
            for place, base in enumerate(BASES)
            for engine in rows
            if base in rows and engine not in BASES[: place + 1]
        }
    _write("confronto.json", table)


def diagnose(_: argparse.Namespace) -> None:
    """Dove si perde il processo, sui piani congelati di PMo. Solo totali per split."""
    lost: dict[str, Counter[str]] = defaultdict(Counter)
    order: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    evidence: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    for instance in corpus.load("pmo"):
        found = outcome(instance.id, "B0")
        if found is None or found.plan is None:
            continue
        plan, reference = ProcessUnderstanding.model_validate(found.plan), read_model(instance.truth.bpmn or "")
        sources = [{"id": one.name, "name": one.name, "content": one.content} for one in instance.sources]
        matched = recognised(plan, reference, found.glossary)
        lost[instance.split] += lost_activities(plan, reference, matched, [one["content"] for one in sources])
        for name, said in (("evidence", proven_after(plan, sources)), ("told", told_after(plan))):
            order[instance.split][name] += order_kept(said, reference, matched)
        behaviour = described(plan, sources, verify_plan_provenance(plan, sources))
        for engine in EXPERIMENTS:
            evidence[instance.split][engine] += evidence_kept(mined(Told(plan), engine), behaviour)
    _write("diagnosi.json", {"commit": _commit(corpus.ROOT), "activities": lost, "order": order, "evidence": evidence})


COMMANDS = {
    "diagnose": diagnose,
    "human": human_ceiling,
    "translate": translate,
    "baselines": baselines,
    "compare": compare_baselines,
    "live": live,
    "freeze": freeze,
    "published-pet": published_pet,
    "kourani-jobs": kourani_jobs,
    "kourani-report": kourani_report,
    "previous": previous_experiment,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--datasets", default="golden,pmo,pet,ambiguity")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--engine", choices=ENGINES, default="B0")
    parser.add_argument("--eventlog", type=Path, help="per B2 e B3: backend/eventlog in un worktree al commit congelato")
    args = parser.parse_args(argv)
    if (args.engine in MINERS) != bool(args.eventlog):
        parser.error(f"--eventlog serve a {', '.join(MINERS)}, e solo a loro")
    if args.eventlog:
        found = _commit(args.eventlog)
        if not found.startswith(MINERS[args.engine]):
            parser.error(f"{args.engine} legge il miner al commit {MINERS[args.engine]}, non a {found[:8]}")
        use_miner(args.eventlog)
    if args.file is None and (args.command in {"live", "translate", "freeze"} or args.command.startswith("kourani")):
        parser.error(f"{args.command} vuole un file")
    COMMANDS[args.command](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
