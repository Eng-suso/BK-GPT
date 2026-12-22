"""Il log reale di un processo confrontato con repliche simulate (fedelta' del gemello).

Era il corpo della route di validazione: qui senza HTTP, perche' lo usano anche
l'AS-IS Twin Agent (`simulation/twin.py`). Le eccezioni dicono cosa non torna;
la route le traduce in 404 e 422.
"""

from __future__ import annotations

from dataclasses import replace

from backend.eventlog import storage
from backend.eventlog.mapping import apply_mapping as read_mapped_events
from backend.eventlog.model import EventLog
from backend.eventlog.readers import read_uploaded_table
from backend.eventlog.synthetic import from_log_events
from backend.eventlog.validation import validate
from backend.simulation.engine import LogEvent, after_warmup, get_engine
from backend.simulation.horizon import horizon_end, within_horizon
from backend.simulation.storage import get_simulation_log_csv, get_simulation_run

MAX_REPLICATIONS = 20


class MappedLogNotFound(LookupError):
    pass


def parse_prosimos_log(csv_text: str) -> list[LogEvent]:
    """Il log salvato di un run, letto tramite la Simulation Engine Interface (ENG-01).

    Una funzione a se' perche' i test sostituiscono qui la lettura.
    """
    return get_engine().read_log(csv_text)


def _real_log(event_log_id: str):
    analysis = storage.get_analysis(event_log_id)
    loaded = storage.load_event_log_file(event_log_id)
    if analysis is None or loaded is None or analysis.event_log.mapping is None:
        raise MappedLogNotFound("Event log mappato non trovato.")
    source, payload = loaded
    table = read_uploaded_table(source.name, payload, source.delimiter)
    real, _ = read_mapped_events(table, analysis.event_log.mapping, source_name=source.name)
    labels = {item.activity: item.element_id for item in analysis.activities.matches if item.element_id}
    real = EventLog(
        origin="real",
        events=tuple(replace(event, activity=labels.get(event.activity, event.activity)) for event in real.events),
        source_name=real.source_name,
    )
    return analysis, source, real


def _simulated_log(run: dict, run_id: int) -> EventLog:
    request = run.get("request") or {}
    csv_text = get_simulation_log_csv(run_id)
    if not csv_text:
        raise ValueError(f"Il log della replica #{run_id} non è disponibile.")
    events = parse_prosimos_log(csv_text)
    if request.get("horizon_days") and request.get("start_date"):
        end = horizon_end(request["start_date"], int(request["horizon_days"]))
        events, _, _ = within_horizon(events, end, int(request["horizon_days"]))
    events = after_warmup(events, int(request.get("warmup_cases") or 0))
    generated = from_log_events(events)
    labels = {
        row["name"]: row["el"]
        for row in (run.get("summary") or {}).get("byActivity", [])
        if isinstance(row.get("name"), str) and isinstance(row.get("el"), str)
    }
    return EventLog(
        origin="simulated",
        events=tuple(replace(event, activity=labels.get(event.activity, event.activity)) for event in generated.events),
    )


def _provenance(run: dict, run_id: int) -> dict:
    request = run.get("request") or {}
    return {
        "runId": run_id,
        "seed": (run.get("result") or {}).get("Seed"),
        "engine": run.get("engine"),
        "engineVersion": (run.get("result") or {}).get("EngineVersion"),
        "scenario": request.get("workspace_scenario"),
        "bpmnFingerprint": request.get("bpmn_fingerprint"),
        "startDate": request.get("start_date"),
        "warmupCases": request.get("warmup_cases") or 0,
    }


def _check_same_group(runs: list[dict]) -> None:
    """Le repliche confrontate sono un gruppo solo, sulla stessa revisione."""
    if len(runs) < 2:
        return
    requests = [run.get("request") or {} for run in runs]
    keys = {
        (request.get("replication_group"), repr(request.get("workspace_scenario")), request.get("bpmn_fingerprint"))
        for request in requests
    }
    if len(keys) > 1 or not all(request.get("replication_group") for request in requests):
        raise ValueError("Le repliche devono appartenere allo stesso gruppo e alla stessa revisione.")


def fidelity_for_runs(event_log_id: str, runs: list[dict]) -> dict:
    """KPI confrontabili e distanze del log reale contro le repliche gia' lette, una per replica.

    Raises:
        MappedLogNotFound: il log non c'e' o non e' mappato.
        ValueError: repliche sbagliate (di un altro processo, non complete, di gruppi
            diversi) o log che non si possono confrontare.
    """
    if not 1 <= len(runs) <= MAX_REPLICATIONS or len({run["id"] for run in runs}) != len(runs):
        raise ValueError(f"Seleziona da 1 a {MAX_REPLICATIONS} repliche distinte.")
    analysis, source, real = _real_log(event_log_id)
    for run in runs:
        if run["process_id"] != source.process_id or run["status"] != "completed":
            raise ValueError(f"La replica #{run['id']} non appartiene al processo o non è completa.")
    _check_same_group(runs)
    result = validate(real, [(run["id"], _simulated_log(run, run["id"])) for run in runs])
    result["quality"] = {
        "rowsExcluded": analysis.quality.rows_excluded,
        "eventsWithoutStart": analysis.quality.events_without_start,
    }
    result["initialActivities"] = sorted({events[0].activity for events in real.cases().values() if events})
    result["provenance"] = {"eventLogId": event_log_id, "runs": [_provenance(run, run["id"]) for run in runs]}
    return result


def fidelity_against_runs(event_log_id: str, run_ids: list[int]) -> dict:
    """Come `fidelity_for_runs`, leggendo le repliche dai loro id (la route).

    Raises:
        MappedLogNotFound: il log non c'e' o non e' mappato.
        ValueError: una replica che non c'e', o le ragioni di `fidelity_for_runs`.
    """
    if not 1 <= len(run_ids) <= MAX_REPLICATIONS or len(set(run_ids)) != len(run_ids):
        raise ValueError(f"Seleziona da 1 a {MAX_REPLICATIONS} repliche distinte.")
    runs = []
    for run_id in run_ids:
        run = get_simulation_run(run_id)
        if run is None:
            raise ValueError(f"La replica #{run_id} non appartiene al processo o non è completa.")
        runs.append({**run, "id": run_id})
    return fidelity_for_runs(event_log_id, runs)
