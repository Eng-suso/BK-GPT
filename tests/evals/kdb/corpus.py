"""I processi del KDB in uno schema solo, qualunque sia il dataset d'origine.

Un'istanza porta le fonti (cio' che il motore puo' leggere) e la verita' (cio'
che solo il valutatore puo' leggere). Sono due oggetti separati apposta: chi
prepara l'ingresso del motore usa `Instance.sources` e niente altro.

Le istanze dello split C (holdout) non si caricano senza `open_holdout=True`:
la chiusura e' nel codice, non solo nel protocollo.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Literal

from lxml import etree
from pydantic import BaseModel, ConfigDict

from tests.evals.graph_metrics import load_golden_cases

ROOT = Path(__file__).resolve().parents[3]
SPLITS_FILE = Path(__file__).with_name("splits.json")

Split = Literal["A", "B", "C"]
DATASETS = ("golden", "pmo", "pet", "kourani", "mangler", "ambiguity")

# Le dimensioni che ogni dataset annota davvero. Una dimensione assente qui non
# si calcola per quel dataset: un modello di riferimento senza corsie non dice
# che il processo non ha attori. `pmo` aggiunge corsie, partecipanti e messaggi
# solo ai modelli che li disegnano (vedi `annotated_dimensions`).
BPMN_DIMENSIONS = frozenset({"activity", "gateway", "decision", "control_flow", "loop"})
DATASET_DIMENSIONS: dict[str, frozenset[str]] = {
    "golden": frozenset(
        {"activity", "decision", "control_flow", "lane", "exception", "evidence", "claim", "contradiction", "missing"}
    ),
    "pmo": BPMN_DIMENSIONS,
    "kourani": BPMN_DIMENSIONS | {"behaviour"},
    "mangler": BPMN_DIMENSIONS,
    "pet": frozenset({"activity", "actor", "object_type", "object_relation", "business_rule", "gateway", "control_flow"}),
    "ambiguity": frozenset({"ambiguity"}),
}

_DRAWN_DIMENSIONS = {
    "lane": "lane",
    "participant": "participant",
    "messageFlow": "message_flow",
    "dataObjectReference": "data_object",
}


class HoldoutSealed(PermissionError):
    """Qualcuno ha chiesto lo split C prima del congelamento dell'algoritmo."""


class DatasetMissing(FileNotFoundError):
    """Il dataset sta nella cache e la cache non ce l'ha."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Source(_Frozen):
    """Un testo che il motore puo' leggere."""

    name: str
    content: str


class ScoredModel(_Frozen):
    """Un modello fatto da una persona sullo stesso testo, con il voto che ha ricevuto."""

    name: str
    xml: str
    quality: float | None


class Provenance(_Frozen):
    dataset: str
    file: str
    sha256: str


class Truth(_Frozen):
    """Cio' che solo il valutatore legge."""

    bpmn: str | None = None
    human_models: tuple[ScoredModel, ...] = ()
    annotations: dict | None = None


class Instance(_Frozen):
    id: str
    dataset: str
    family: str
    split: Split
    domain: str
    language: str
    sources: tuple[Source, ...]
    truth: Truth
    dimensions: frozenset[str]
    provenance: Provenance


def _fetch_module():
    spec = importlib.util.spec_from_file_location("fetch_datasets", ROOT / "scripts" / "fetch_datasets.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dataset_dir(dataset_id: str) -> Path:
    """La cartella di un dataset del manifest; dice come scaricarlo se manca."""
    module = _fetch_module()
    path = module.dataset_path(module.load_manifest()[dataset_id])
    if not path.is_dir():
        raise DatasetMissing(f"{dataset_id}: esegui `uv run python scripts/fetch_datasets.py fetch {dataset_id}`")
    return path


@lru_cache(maxsize=1)
def _splits() -> dict[str, dict[str, str]]:
    data = json.loads(SPLITS_FILE.read_text(encoding="utf-8"))
    return {
        member: {"family": name, "split": family["split"]}
        for name, family in data["families"].items()
        for member in family["members"]
    }


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip()


def _provenance(dataset: str, path: Path, base: Path) -> Provenance:
    return Provenance(
        dataset=dataset,
        file=path.relative_to(base).as_posix(),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def annotated_dimensions(dataset: str, bpmn: str | None) -> frozenset[str]:
    """Le dimensioni del dataset, piu' quelle che questo riferimento disegna."""
    found = set(DATASET_DIMENSIONS[dataset])
    if bpmn is not None:
        drawn = {etree.QName(element).localname for element in etree.fromstring(bpmn.encode()).iter(etree.Element)}
        found |= {name for tag, name in _DRAWN_DIMENSIONS.items() if tag in drawn}
    return frozenset(found)


Raw = tuple[str, str, str, tuple[Source, ...], Truth, Provenance]  # id, dominio, lingua, fonti, verita', origine


def _golden() -> Iterator[Raw]:
    base = ROOT / "tests" / "golden"
    for case in load_golden_cases(base):
        sources = tuple(Source(name=s["name"], content=s["content"]) for s in case.source_texts())
        file = case.root / "expected.json"
        truth = Truth(annotations=json.loads(file.read_text(encoding="utf-8")))
        yield case.case_id, "operations", "it", sources, truth, _provenance("golden", file, base)


_PMO_ORIGIN = ((20, "kourani"), (24, "camunda"), (48, "mangler"), (54, "pet"), (55, "ccc19"))


def pmo_origin(number: int) -> str:
    """Da quale raccolta PMo ha preso la coppia (ATTRIBUTION.md)."""
    return next(name for last, name in _PMO_ORIGIN if number <= last)


def _pmo() -> Iterator[Raw]:
    base = dataset_dir("pmo")
    for path in sorted((base / "descriptions").glob("*.txt")):
        bpmn = _text(base / "bpmn" / f"{path.stem}.bpmn")
        sources = (Source(name="descrizione", content=_text(path)),)
        yield path.stem, pmo_origin(int(path.stem)), "en", sources, Truth(bpmn=bpmn), _provenance("pmo", path, base)


def _pet() -> Iterator[Raw]:
    base = dataset_dir("llm-process-generation")
    path = base / "res" / "data" / "pet" / "all.new.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        document = json.loads(line)
        annotations = {key: document[key] for key in ("tokens", "mentions", "entities", "relations")}
        sources = (Source(name="descrizione", content=document["text"]),)
        yield document["id"], "pet", "en", sources, Truth(annotations=annotations), _provenance("pet", path, base)


def _kourani() -> Iterator[Raw]:
    base = dataset_dir("kourani-llm-process-modeling")
    texts = base / "ground_truth" / "ground_truth_process_descriptions"
    for path in sorted(texts.glob("*/*.txt")):
        sources = (Source(name="descrizione", content=_text(path)),)
        logs = f"ground_truth/ground_truth_xes_one_trace_per_variant/{path.stem}"
        truth = Truth(annotations={"log": logs, "length": path.parent.name})
        yield f"{path.parent.name}-{path.stem}", "kourani", "en", sources, truth, _provenance("kourani", path, base)


def _quality(path: Path) -> float | None:
    try:
        return float(_text(path))
    except (ValueError, FileNotFoundError):
        return None


def _mangler() -> Iterator[Raw]:
    base = dataset_dir("mangler-klievtsova")
    for path in sorted((base / "bpmn").glob("*.txt")):
        text = _text(path)
        head = [line.split(":", 1) for line in text.splitlines()[:5] if line.lower().startswith("category:")]
        models = tuple(
            ScoredModel(
                name=model.name.split(".")[0],
                xml=_text(model),
                quality=_quality(model.with_name(model.name.replace(".bpmn2.xml", ".quality.txt"))),
            )
            for model in sorted(path.with_suffix("").glob("*.bpmn2.xml"))
        )
        domain = head[0][1].strip().casefold() if head else "?"
        sources = (Source(name="descrizione", content=text),)
        yield path.stem, domain, "en", sources, Truth(human_models=models), _provenance("mangler", path, base)


def _ambiguity() -> Iterator[Raw]:
    base = dataset_dir("process-ambiguity")
    path = base / "all.csv"
    rows: dict[str, list[dict]] = {}
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            rows.setdefault(row["filename"].removesuffix("_admin.xmi"), []).append(row)
    for name, sentences in sorted(rows.items(), key=lambda item: int(item[0])):
        kept = [
            {"sentence": row["sentence"] or "", "ambiguous": int(row["ambiguity_num"] or 0) > 0} for row in sentences
        ]
        sources = (Source(name="descrizione", content=" ".join(item["sentence"] for item in kept)),)
        yield name, "ambiguity", "en", sources, Truth(annotations={"sentences": kept}), _provenance(
            "ambiguity", path, base
        )


_LOADERS = {
    "golden": _golden,
    "pmo": _pmo,
    "pet": _pet,
    "kourani": _kourani,
    "mangler": _mangler,
    "ambiguity": _ambiguity,
}


def raw_instances(dataset: str) -> Iterator[Raw]:
    """Le voci di un dataset senza split: serve solo a chi costruisce gli split."""
    return _LOADERS[dataset]()


def load(
    dataset: str, *, splits: frozenset[str] | set[str] = frozenset("AB"), open_holdout: bool = False
) -> list[Instance]:
    """Le istanze di un dataset negli split chiesti; C solo con `open_holdout`."""
    if "C" in splits and not open_holdout:
        raise HoldoutSealed("lo split C resta chiuso fino al congelamento dell'algoritmo (M1-PROTOCOLLO.md, regola 4)")
    found = []
    for name, domain, language, sources, truth, provenance in raw_instances(dataset):
        key = f"{dataset}:{name}"
        place = _splits().get(key)
        if place is None:
            raise KeyError(f"{key} non ha uno split: rigenera splits.json con tests.evals.kdb.families")
        if place["split"] not in splits:
            continue
        found.append(
            Instance(
                id=key,
                dataset=dataset,
                family=place["family"],
                split=place["split"],
                domain=domain,
                language=language,
                sources=sources,
                truth=truth,
                dimensions=annotated_dimensions(dataset, truth.bpmn),
                provenance=provenance,
            )
        )
    return found
