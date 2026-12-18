"""GT-01: il log As-Is come lo vede DeliR, con la qualita' dei dati della variante.

Dal log vero si tolgono le informazioni che un gestionale non registra (abilitazione, cause
delle attese) e si applica ``Company.observation``: eventi persi, risorse mancanti, rumore sui
tempi, finestra di estrazione. Gli errori si estraggono da un flusso proprio, separato dalla
simulazione, quindi lo stesso log vero da' sempre lo stesso log osservato.
"""

from __future__ import annotations

import csv
import gzip
import io
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tests.simulation.benchmark.ground_truth.company import START, WAIT_CAUSES, Company
from tests.simulation.benchmark.ground_truth.simpy_generator import Run, stream

ORIGIN = datetime.fromisoformat(START)
COLUMNS = ("case_id", "activity", "resource", "start_time", "end_time", "urgent")
TRUTH_COLUMNS = ("case_id", "activity_id", "activity", "resource", "enable", "start", "end", *WAIT_CAUSES)


@dataclass(frozen=True, slots=True)
class Row:
    case: str
    activity: str
    resource: str  # "" se il gestionale non l'ha registrata
    start: float
    end: float
    urgent: bool


def observed(company: Company, run: Run) -> list[Row]:
    spec = company.observation
    rng = stream(run.seed, "observation", company.id)
    names = {a.id: a.name for a in company.activities}
    urgent = {c.id: c.urgent for c in run.cases}
    rows: list[Row] = []
    for event in run.events:
        # Sempre tre estrazioni per evento: la scelta di una non sposta le altre.
        lost, anonymous = rng.random(), rng.random()
        noise = (rng.gauss(0.0, spec.timestamp_noise), rng.gauss(0.0, spec.timestamp_noise)) if spec.timestamp_noise else (0.0, 0.0)
        start = max(event.start + noise[0], 0.0)
        end = max(event.end + noise[1], start)
        # Fuori dalla finestra d'estrazione: prima, il caso si vede senza l'inizio; dopo, senza la fine.
        if lost < spec.missing_events or start < spec.censor_start or end > spec.censor_end:
            continue
        resource = "" if anonymous < spec.missing_resource else event.resource
        rows.append(Row(f"{company.id}-{event.case:05d}", names[event.activity], resource, start, end, urgent[event.case]))
    rows.sort(key=lambda r: (r.start, r.case, r.activity))
    return rows


def _timestamp(seconds: float) -> str:
    return (ORIGIN + timedelta(seconds=seconds)).astimezone(UTC).isoformat(timespec="milliseconds")


def write_csv_gz(path: Path, header: tuple[str, ...], rows: list[tuple[object, ...]]) -> None:
    """CSV compresso riproducibile: nessun nome ne' data nell'intestazione gzip."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as handle:
        handle.write(buffer.getvalue().encode("utf-8"))


def write_observed(path: Path, rows: list[Row]) -> None:
    write_csv_gz(path, COLUMNS, [
        (r.case, r.activity, r.resource, _timestamp(r.start), _timestamp(r.end), int(r.urgent)) for r in rows
    ])


def write_truth_events(path: Path, company: Company, run: Run) -> None:
    names = {a.id: a.name for a in company.activities}
    write_csv_gz(path, TRUTH_COLUMNS, [
        (f"{company.id}-{e.case:05d}", e.activity, names[e.activity], e.resource,
         round(e.enable, 3), round(e.start, 3), round(e.end, 3), *(round(w, 3) for w in e.waits))
        for e in run.events
    ])
