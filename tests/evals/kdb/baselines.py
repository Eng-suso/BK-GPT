"""Le baseline di KD-M3: gli stessi esiti congelati, disegnati da ogni motore e misurati allo stesso modo.

`B0` e' il canvas che il prodotto ha salvato davvero. `B1`-`B3` ridisegnano lo
stesso piano (vedi `engines.py`). `S1` e' ProMoAI, il metodo pubblicato, sullo
stesso testo e con lo stesso modello: non ha un piano, solo un BPMN.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping

from backend.process_understanding import ProcessUnderstanding
from tests.evals.kdb import corpus
from tests.evals.kdb.corpus import Instance
from tests.evals.kdb.engines import draw
from tests.evals.kdb.evaluate import Outcome, Report, score
from tests.evals.kdb.live import TITLE, file_name
from tests.evals.kdb.scores import paired_difference

FROZEN = corpus.ROOT / "tests" / "fixtures" / "kdb"
PUBLISHED = "S1"
ENGINES = ("B0", "B1", "B2", "B3", PUBLISHED)


def _read(kind: str, instance_id: str) -> dict:
    path = FROZEN / kind / file_name(instance_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def outcome(instance_id: str, engine: str) -> Outcome | None:
    """Cio' che quel motore consegna per l'istanza; `None` se la corsa non l'ha toccata."""
    if engine == PUBLISHED:
        row = _read("promoai", instance_id)
        return Outcome(row["xml"], error=row["error"], seconds=row["seconds"] - row["waited_seconds"]) if row else None
    row = _read("live", instance_id)
    if not row:
        return None
    seconds = row["seconds"] - row["waited_seconds"]
    if row["plan"] is None:
        return Outcome(None, error=row["error"], seconds=seconds)
    xml, error = row["xml"], ""
    if engine != "B0":
        try:
            xml = draw(ProcessUnderstanding.model_validate(row["plan"]), TITLE, engine)
        except Exception as failure:  # noqa: BLE001 - un motore che cade su un piano e' un risultato, e vale zero
            xml, error = None, f"{type(failure).__name__}: {failure}"[:300]
    return Outcome(xml, plan=row["plan"], glossary=_read("glossary", instance_id), error=error, seconds=seconds)


def scored(datasets: list[str], engine: str) -> Iterator[tuple[Instance, Outcome, Report]]:
    for dataset in datasets:
        for instance in corpus.load(dataset):
            if found := outcome(instance.id, engine):
                yield instance, found, score(instance, found)


def headline(report: Mapping) -> dict[str, float]:
    """I numeri di un processo su cui si confrontano due motori."""
    values = {name: counts["f1"] for name, counts in (report.get("counts") or {}).items()}
    for view, found in (report.get("behaviour") or {}).items():
        values |= {f"behaviour_{view}_{name}": found[name] for name in ("f1", "balanced") if found.get(name) is not None}
    if "similarity" in report:
        values["similarity"] = report["similarity"]
    return values


def compare_engines(first: list[dict], second: list[dict]) -> dict[str, dict]:
    """Misura per misura, la differenza a coppie fra due motori sulle istanze che hanno entrambi."""
    family = {row["instance"]: row["family"] for row in [*first, *second]}
    tables = [{row["instance"]: headline(row) for row in rows} for rows in (first, second)]
    names = sorted({name for table in tables for values in table.values() for name in values})
    found = {}
    for name in names:
        columns = [{key: values[name] for key, values in table.items() if name in values} for table in tables]
        if difference := paired_difference(columns[0], columns[1], family):
            found[name] = difference
    return found
