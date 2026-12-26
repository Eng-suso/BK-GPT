"""Le baseline di KD-M3: gli stessi esiti congelati, disegnati da ogni motore e misurati allo stesso modo.

`B0` e' il canvas che il prodotto ha salvato davvero. `B1`-`B3` ridisegnano lo
stesso piano (vedi `engines.py`). `S1` e' ProMoAI, il metodo pubblicato, sullo
stesso testo e con lo stesso modello: non ha un piano, solo un BPMN. `oggi` e'
il prodotto di questo checkout sugli stessi piani; la sua tabella, chiusa una
milestone, si congela col nome della milestone (`MILESTONES`).
"""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterable, Iterator, Mapping

from backend.process_understanding import ProcessUnderstanding
from tests.evals.kdb import corpus
from tests.evals.kdb.corpus import Instance
from tests.evals.kdb.engines import ACTIONS, CURRENT, EXPERIMENTS, draw
from tests.evals.kdb.evaluate import Outcome, Report, score
from tests.evals.kdb.live import TITLE, file_name
from tests.evals.kdb.scores import paired_difference, percentile

FROZEN = corpus.ROOT / "tests" / "fixtures" / "kdb"
PUBLISHED = "S1"
ENGINES = ("B0", "B1", "B2", "B3", PUBLISHED, CURRENT, ACTIONS, *EXPERIMENTS)
MILESTONES = ("KD-M4",)
# I termini di paragone: il prodotto di partenza, il metodo pubblicato, l'ultima milestone chiusa.
BASES = ("B0", PUBLISHED, *MILESTONES[-1:])


def _read(kind: str, instance_id: str) -> dict:
    """Un esito congelato (`benchmark_kdb freeze`): un archivio per genere, un JSON per istanza."""
    with zipfile.ZipFile(FROZEN / f"{kind}.zip") as book:
        name = file_name(instance_id)
        return json.loads(book.read(name)) if name in book.namelist() else {}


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
    glossary = _read("glossary", instance_id)
    if not glossary and not instance_id.startswith("golden:"):
        raise FileNotFoundError(f"{instance_id}: manca il glossario, esegui `benchmark_kdb translate`")
    xml, error = row["xml"], row["error"]
    if engine != "B0":
        try:
            error = ""
            xml = draw(ProcessUnderstanding.model_validate(row["plan"]), TITLE, engine)
        except Exception as failure:  # noqa: BLE001 - un motore che cade su un piano e' un risultato, e vale zero
            xml, error = None, f"{type(failure).__name__}: {failure}"[:300]
    return Outcome(xml, plan=row["plan"], glossary=glossary, error=error, seconds=seconds)


def scored(datasets: list[str], engine: str) -> Iterator[tuple[Instance, Outcome, Report]]:
    for dataset in datasets:
        for instance in corpus.load(dataset):
            if found := outcome(instance.id, engine):
                yield instance, found, score(instance, found)


def operations(instance_ids: Iterable[str]) -> dict:
    """Quanto e' costata la corsa dal vivo: tempo, chiamate, token, tentativi andati a vuoto.

    Il tempo e' al netto dell'attesa del turno. Con piu' interviste lette insieme
    le attese si sovrappongono e il netto e' una stima per difetto.
    """
    rows = [row for name in instance_ids if (row := _read("live", name))]
    columns = {
        "seconds": [max(0.0, row["seconds"] - row["waited_seconds"]) for row in rows],
        **{name: [float(row["usage"].get(name, 0)) for row in rows] for name in ("calls", "input_tokens", "output_tokens")},
    }
    return {
        "model": sorted({row["model"] for row in rows}),
        "timeout_seconds": sorted({tuple(row["timeout_seconds"]) for row in rows}),
        "delivered": sum(row["xml"] is not None for row in rows),
        "delivered_first_time": sum(row["xml"] is not None and not row["failures"] for row in rows),
        "repairs": sum(row["repairs"] for row in rows),
        **{
            name: {"total": round(sum(values), 1), **{f"p{int(q * 100)}": percentile(values, q) for q in (0.5, 0.95, 0.99)}}
            for name, values in columns.items()
        },
    } if rows else {}


def headline(report: Mapping) -> dict[str, float]:
    """I numeri di un processo su cui si confrontano due motori."""
    # Niente da trovare e niente trovato: come nelle tabelle, il caso non dice nulla.
    values = {n: c["f1"] for n, c in (report.get("counts") or {}).items() if c["produced"] or c["expected"]}
    for view, found in (report.get("behaviour") or {}).items():
        values |= {f"behaviour_{view}_{name}": found[name] for name in ("f1", "balanced") if found.get(name) is not None}
    if "similarity" in report:
        values["similarity"] = report["similarity"]
    return values


def compare_engines(first: list[dict], second: list[dict]) -> dict[str, dict]:
    """Misura per misura, la differenza a coppie fra due motori sulle istanze che hanno entrambi."""
    family = {row["instance"]: row["family"] for row in [*first, *second]}
    tables = [{row["instance"]: headline(row) for row in rows} for rows in (first, second)]
    # Dove uno solo dei due non ha disegnato nulla, e nulla c'era, quello ha ragione: vale 1 contro chi ha inventato.
    empty = [
        {
            (row["instance"], name)
            for row in rows
            if not row.get("error")
            for name, c in row["counts"].items()
            if not (c["produced"] or c["expected"])
        }
        for rows in (first, second)
    ]
    names = sorted({name for table in tables for values in table.values() for name in values})
    found = {}
    for name in names:
        columns = [{key: values[name] for key, values in table.items() if name in values} for table in tables]
        for mine, other, silent in ((*columns, empty[0]), (*columns[::-1], empty[1])):
            mine |= {key: 1.0 for key in other if (key, name) in silent}
        if difference := paired_difference(columns[0], columns[1], family):
            found[name] = difference
    return found
