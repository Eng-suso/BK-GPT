"""Quanto puo' essere grande un event log, formato per formato.

Il limite non e' nel formato del file ma nella memoria della macchina: lo stesso GB sono due milioni di eventi larghi
o quindici milioni di righe corte. Per questo i tetti sono due, i byte del file e gli eventi, e cambiano con la
macchina. Ogni numero viene da una misura: ``docs/launch/benchmark-file-grandi.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.eventlog import linked_tables, workbook
from backend.eventlog.ocel_reading import format_of
from backend.settings import settings

MB = 1024 * 1024


@dataclass(frozen=True, slots=True)
class LogLimits:
    """Byte ammessi per formato (il file com'e' sul computer del consulente) ed eventi analizzabili."""

    table: int
    xes: int
    workbook: int
    objects: int
    linked: int
    events: int
    #: Righe di un foglio Excel da venti colonne: aperto sta intero in memoria, e i byte del file non lo dicono.
    sheet_rows: int
    #: Quanti log grandi restano aperti insieme, ognuno nel suo processo.
    open_logs: int

    def of(self, filename: str) -> int:
        name = filename.lower()
        if name.endswith(linked_tables.SUFFIX):
            return self.linked
        if name.endswith(".xes"):
            return self.xes
        if workbook.is_workbook(name):
            return self.workbook
        return self.objects if format_of(name) is not None else self.table

    def largest(self) -> int:
        return max(self.table, self.xes, self.workbook, self.objects, self.linked)


#: Per memoria della macchina, in GB (``settings.machine_memory_gb``).
_BY_MACHINE: dict[int, LogLimits] = {
    16: LogLimits(
        table=200 * MB, xes=400 * MB, workbook=15 * MB, objects=200 * MB, linked=100 * MB,
        events=1_600_000, sheet_rows=300_000, open_logs=1,
    ),
    32: LogLimits(
        table=1024 * MB, xes=1024 * MB, workbook=50 * MB, objects=200 * MB, linked=200 * MB,
        events=4_000_000, sheet_rows=1_048_575, open_logs=2,
    ),
}


def current() -> LogLimits:
    return _BY_MACHINE[settings.machine_memory_gb]


def too_large(filename: str) -> str:
    """Il messaggio per un file oltre il limite del suo formato."""
    return f"Il file supera il limite di {current().of(filename) // MB:,} MB per questo formato.".replace(",", ".")
