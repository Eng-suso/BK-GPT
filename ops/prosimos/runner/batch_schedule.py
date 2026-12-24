"""Attivita' che partono a lotti, a orari fissi (CORE-M7), applicate dal runner.

"I pagamenti partono il giovedi' alle 17": quello che arriva prima aspetta, e
all'orario parte tutto insieme. Le risorse lo lavorano poi nel loro calendario,
una pratica dopo l'altra. Il ``batch_processing`` di Prosimos ragiona sul numero
di casi, vuole lotti di almeno due e chiude a modo suo quelli rimasti: un orario
fisso non lo esprime.

Il runner sposta in avanti il momento in cui un'attivita' con la sezione DeliR
``delir_batch_schedules`` entra nella coda del motore, fino al prossimo lotto. Nel
log resta il momento in cui era pronta, cosi' l'attesa del lotto si vede. Nessun
numero casuale in piu': stesso seed, stesso run.

Come ``duration_windows``, tocca dettagli interni di Prosimos: vale per ``SUPPORTED``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from importlib.metadata import version

SECTION = "delir_batch_schedules"
SUPPORTED = "2.1.0"
_DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


@dataclass(frozen=True)
class Schedule:
    days: frozenset[int]
    at: time


# Il run in corso: gli orari per attivita', e quando era pronta ogni esecuzione che aspetta il lotto.
_active: dict[str, Schedule] = {}
_ready: dict[tuple[int, str], list[tuple[float, datetime]]] = {}
_installed = False


def parse_schedules(raw: object) -> dict[str, Schedule]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("serve un oggetto attivita' -> orario")
    out = {}
    for task_id, schedule in raw.items():
        days = frozenset(_DAYS.index(day) for day in schedule["days"])
        if not days:
            raise ValueError(f"{task_id}: serve almeno un giorno")
        out[str(task_id)] = Schedule(days, time.fromisoformat(schedule["time"]))
    return out


def next_batch(schedule: Schedule, moment: datetime) -> datetime:
    """Il primo lotto da ``moment`` in poi: chi e' pronto all'orario esatto parte con quello."""
    today = moment.replace(hour=schedule.at.hour, minute=schedule.at.minute, second=schedule.at.second, microsecond=0)
    # Fino a sette giorni dopo: se oggi l'orario e' passato, puo' essere lo stesso giorno della prossima settimana.
    return next(
        batch for batch in (today + timedelta(days=ahead) for ahead in range(8))
        if batch >= moment and batch.weekday() in schedule.days
    )


def check_engine() -> None:
    if version("prosimos") != SUPPORTED:
        raise ValueError(f"le partenze a lotti richiedono prosimos {SUPPORTED}, qui c'e' {version('prosimos')}")


@contextmanager
def applied(schedules: dict[str, Schedule]) -> Iterator[None]:
    """Gli orari valgono per il run eseguito dentro il blocco, poi spariscono."""
    if not schedules:
        yield
        return
    check_engine()
    _install()
    _active.clear()
    _ready.clear()
    _active.update(schedules)
    try:
        yield
    finally:
        _active.clear()
        _ready.clear()


def _install() -> None:
    global _installed
    if _installed:
        return
    from prosimos.execution_info import TaskEvent
    from prosimos.simulation_engine import SimBPMEnv

    enqueue = SimBPMEnv.append_enabled_event_to_queue
    init = TaskEvent.__init__

    def append(self, enabled_event, is_arrival_event, case_priority):
        schedule = _active.get(enabled_event.task_id)
        if schedule is None:
            return enqueue(self, enabled_event, is_arrival_event, case_priority)
        ready = (enabled_event.enabled_at, enabled_event.enabled_datetime)
        batch = next_batch(schedule, ready[1])
        waiting = copy(enabled_event)
        waiting.enabled_at = ready[0] + (batch - ready[1]).total_seconds()
        waiting.enabled_datetime = batch
        _ready.setdefault((waiting.p_case, waiting.task_id), []).append(ready)
        # La coda degli arrivi e' gia' in ordine di arrivo: chi aspetta un lotto va in quella delle attivita' pronte.
        return enqueue(self, waiting, False, case_priority)

    def started(self, p_case, task_id, resource_id, resource_available_at=None, enabled_at=None,
                enabled_datetime=None, bpm_env=None, num_tasks_in_batch=0, batch_id=None):
        waiting = _ready.get((p_case, task_id))
        if waiting:
            enabled_at, enabled_datetime = waiting.pop(0)
        init(self, p_case, task_id, resource_id, resource_available_at, enabled_at,
             enabled_datetime, bpm_env, num_tasks_in_batch, batch_id)

    SimBPMEnv.append_enabled_event_to_queue = append
    TaskEvent.__init__ = started
    _installed = True
