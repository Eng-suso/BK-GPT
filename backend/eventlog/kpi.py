"""KPI di un event log canonico con lo stesso calcolo del log simulato.

Il riassunto viene da ``log_processor`` (la stessa funzione che legge i run di
Prosimos), cosi' "cycle time" vuol dire la stessa cosa sui due lati del
confronto. Cio' che un log reale non sa non diventa zero:

- **abilitazione**: un log reale registra inizio e fine, non quando l'attivita'
  e' diventata eseguibile (a meno che la colonna sia mappata, come nei log
  simulati esportati). Altrimenti si usa la fine dell'evento precedente dello stesso
  caso (convenzione del process mining); il primo evento parte dal suo inizio;
- **inizio mancante**: con solo il completamento l'attesa non si separa dalla
  lavorazione, quindi tutte e due sono assenti. Se l'inizio c'e' solo su una parte
  degli eventi si misurano dove c'e': per attivita' sugli eventi che lo hanno, per
  il processo sui casi che lo hanno su ogni evento (``timedCases``);
- **sospensioni**: il tempo fra una sospensione e la ripresa e' attesa, non lavorazione
  (``paused``), se il log le registra;
- **utilizzo**: senza calendari di disponibilita' non si misura: assente;
- **costo**: somma dei costi degli eventi se la colonna e' mappata, altrimenti assente.
"""

from __future__ import annotations

from typing import Literal

from backend.eventlog.model import CanonicalEvent, EventLog
from backend.simulation.engine import LogEvent, get_engine

Timing = Literal["start_and_end", "complete_only", "mixed"]


def to_log_events(log: EventLog) -> list[LogEvent]:
    """Gli eventi nella forma del calcolatore dei KPI, con l'abilitazione ricavata.

    Un evento senza inizio parte dall'abilitazione: serve alla durata del caso, non
    a misurare attesa e lavorazione (vedi ``_keep_measured_times``).
    """
    events: list[LogEvent] = []
    for case_events in log.cases().values():
        previous_end: float | None = None
        for event in case_events:
            end = event.end.timestamp()
            start = event.start.timestamp() if event.start else None
            if event.enabled is not None:
                enable = event.enabled.timestamp()
            else:
                enable = previous_end if previous_end is not None else (start if start is not None else end)
            if start is not None:
                enable = min(enable, start)
            events.append(LogEvent(
                case_id=event.case_id,
                activity=event.activity,
                enable=enable,
                start=start if start is not None else enable,
                end=end,
                resource=event.resource or "",
                paused=event.paused(),
            ))
            previous_end = end if previous_end is None else max(previous_end, end)
    return events


def percentile(values: list[float], fraction: float) -> float:
    """Percentile interpolato fra i due valori vicini; ``values`` non vuota."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    return ordered[lower] + (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower]) * (position - lower)


def case_durations(log: EventLog) -> dict[str, float]:
    """Durata di ogni caso in secondi, dalla prima abilitazione all'ultima fine: la stessa del riassunto."""
    first: dict[str, float] = {}
    last: dict[str, float] = {}
    for event in to_log_events(log):
        first[event.case_id] = min(first.get(event.case_id, event.enable), event.enable)
        last[event.case_id] = max(last.get(event.case_id, event.end), event.end)
    return {case_id: max(0.0, last[case_id] - first[case_id]) for case_id in first}


def timing(log: EventLog) -> Timing:
    with_start = sum(1 for event in log.events if event.start is not None)
    if with_start == len(log.events):
        return "start_and_end"
    return "complete_only" if with_start == 0 else "mixed"


def summarize(log: EventLog, name_to_element_id: dict[str, str] | None = None) -> dict:
    """I KPI del log, con ``timing`` e ``source`` per dire su cosa si basano."""
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: niente da misurare.")
    timed = to_log_events(log)
    summary = get_engine().summarize_events(timed, name_to_element_id=name_to_element_id or {})
    summary["cost"] = _cost(log.events, len({e.case_id for e in log.events}))
    summary["byResource"] = []
    summary["timing"] = timing(log)
    if summary["timing"] != "start_and_end":
        _keep_measured_times(summary, log, timed)
    if (pauses := _pauses(log)) is not None:
        summary["paused"] = {"avg": pauses}
    summary["firstEnableObserved"] = all(events[0].enabled is not None for events in log.cases().values())
    summary["enablementObserved"] = all(event.enabled is not None for event in log.events)
    summary["source"] = log.origin
    return summary


def _pauses(log: EventLog) -> float | None:
    """La parte dell'attesa media passata in sospensione, sugli stessi casi dell'attesa."""
    whole = [events for events in log.cases().values() if all(event.start is not None for event in events)]
    total = sum(event.paused() for events in whole for event in events)
    return total / len(whole) if total else None


def _keep_measured_times(summary: dict, log: EventLog, enabled: list[LogEvent]) -> None:
    """Attesa, lavorazione e cio' che ne deriva solo dove il log registra l'inizio; altrove ``None``."""
    # L'abilitazione viene dall'evento precedente del caso: si ricava sul log intero,
    # poi si tengono solo gli eventi con l'inizio.
    canonical = [event for events in log.cases().values() for event in events]
    started = [ev for ev, source in zip(enabled, canonical, strict=True) if source.start is not None]
    without_start = {event.case_id for event in log.events if event.start is None}
    timed = [ev for ev in started if ev.case_id not in without_start]

    process = get_engine().summarize_events(timed, name_to_element_id={}) if timed else {}
    summary["waiting"] = process.get("waiting")
    summary["processing"] = process.get("processing")
    summary["timedCases"] = process.get("casesCompleted", 0)
    # Il collo di bottiglia si decide sulle code: con una parte delle attese ignota non si indica.
    summary["bottleneck"] = None

    activities = get_engine().summarize_events(started, name_to_element_id={})["byActivity"] if started else []
    measured = {row["name"]: row for row in activities}
    for row in summary["byActivity"]:
        times = measured.get(row["name"])
        row["timedCount"] = times["count"] if times else 0
        row["wait"] = times["wait"] if times else None
        row["processing"] = times["processing"] if times else None
        if row["timedCount"] < row["count"]:
            row["queue"] = row["cycleContributionPct"] = row["casesAffectedPct"] = None


def _cost(events: tuple[CanonicalEvent, ...], cases: int) -> dict | None:
    # Un evento presente in piu' casi e' costato una volta sola.
    costs = {event.source_row or -position: event.cost for position, event in enumerate(events, 1) if event.cost is not None}
    if not costs:
        return None
    total = sum(costs.values())
    return {"total": total, "perCase": total / cases if cases else None, "eventsWithCost": len(costs)}
