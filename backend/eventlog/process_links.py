"""I passaggi fra i processi di un'azienda, visti nei loro event log (``links``).

La mappa suggerisce una freccia quando la fine di un processo ha lo stesso nome dell'inizio
di un altro. Qui si guarda se i dati lo confermano, su tutte le coppie: cosi' si vedono
anche i passaggi che nessuno ha disegnato.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import combinations

from backend.eventlog import links, questions, storage, workbench
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.links import Finding, Link, LinkedCase, LogCodes
from backend.schemas.eventlog import (
    ChooseLinkRequest,
    EventLogResponse,
    LinkedCaseResponse,
    LinkedCasesResponse,
    ProcessLinkResponse,
    ProcessLinksResponse,
    ProcessLogResponse,
    SeparateProcessesResponse,
)
from backend.workspace_database import list_client_processes

logger = logging.getLogger(__name__)

#: Quanto resta in memoria dei log gia' letti: casi e codici, in tutto. Un log da 250.000 casi ne ha circa un milione.
MAX_KEPT = 1_000_000
#: Un passaggio e' spiegato da un processo in mezzo se quello raccoglie quasi tutti gli stessi casi.
THROUGH_SHARE = 0.8


class ProcessNotFound(LookupError):
    """Il processo non e' di questa azienda, o non ha un event log mappato."""


@dataclass(frozen=True, slots=True)
class _Used:
    """Il log con cui un processo entra nella mappa."""

    process_id: str
    log: EventLogResponse
    file: workbench.LogFile


type _Key = tuple[object, ...]


class _Kept[T]:
    """Le ultime risposte gia' calcolate, finche' stanno sotto ``limit``: la mappa si riapre senza rileggere i file."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._lock = threading.Lock()
        self._items: OrderedDict[_Key, tuple[int, T]] = OrderedDict()

    def get(self, key: _Key) -> T | None:
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key][1]

    def put(self, key: _Key, value: T, *, size: int = 1) -> None:
        with self._lock:
            self._items[key] = size, value
            while sum(kept for kept, _ in self._items.values()) > self._limit and self._items:
                self._items.popitem(last=False)


_codes_kept: _Kept[LogCodes] = _Kept(MAX_KEPT)
_links_kept: _Kept[tuple[tuple[Link, bool] | None]] = _Kept(1_000)
_cases_kept: _Kept[list[LinkedCase]] = _Kept(MAX_KEPT)


def company_links(client_id: str) -> ProcessLinksResponse:
    """I processi dell'azienda con il loro log, e i passaggi che i dati mostrano fra loro.

    Un file che non si legge non ferma gli altri: il suo processo torna ``failed``.
    """
    processes = [process["id"] for process in list_client_processes(client_id)]
    logs = storage.logs_in_use(processes)
    choices = storage.link_choices([log.id for log, _ in logs.values()])
    described = {process_id: _described(process_id, logs.get(process_id)) for process_id in processes}
    readable = [_Used(process_id, *logs[process_id]) for process_id, item in described.items() if item.state == "ready"]
    read: dict[str, LogCodes | None] = {}

    def codes_of(used: _Used) -> LogCodes | None:
        # Un log si legge solo per una coppia mai vista, e una volta sola.
        if used.process_id not in read:
            try:
                read[used.process_id] = _codes(used, choices)
            except (ValueError, RuntimeError):
                logger.warning("event log %s non letto per la mappa", used.log.id, exc_info=True)
                read[used.process_id] = None
                described[used.process_id].state = "failed"
        return read[used.process_id]

    found: list[ProcessLinkResponse] = []
    separate: list[SeparateProcessesResponse] = []
    for one, other in combinations(readable, 2):
        if _same_cases(one, other):
            continue
        chosen, columns = _choice(one.log, other.log, choices)
        if chosen and columns is None:
            separate.append(SeparateProcessesResponse(process_id=one.process_id, other_process_id=other.process_id))
            continue
        key = _key(one), _key(other), columns
        kept = _links_kept.get(key)
        if kept is None:
            codes, other_codes = codes_of(one), codes_of(other)
            if codes is None or other_codes is None:
                continue
            kept = (links.find_link(codes, other_codes, columns=columns),)
            _links_kept.put(key, kept)
        if kept[0] is not None:
            link, swapped = kept[0]
            ends = (other.process_id, one.process_id) if swapped else (one.process_id, other.process_id)
            found.append(ProcessLinkResponse(
                from_process_id=ends[0], to_process_id=ends[1], chosen=chosen, **_fields(link)
            ))
    _mark_indirect(found)
    return ProcessLinksResponse(processes=list(described.values()), links=found, separate=separate)


def _described(process_id: str, used: tuple[EventLogResponse, workbench.LogFile] | None) -> ProcessLogResponse:
    if used is None:
        return ProcessLogResponse(process_id=process_id, state="no_log")
    log, _ = used
    return ProcessLogResponse(
        process_id=process_id, state="not_mapped" if log.mapping is None else "ready",
        event_log_id=log.id, name=log.titled(), columns=log.columns,
        timezone=log.mapping.timestamps.timezone if log.mapping else None,
    )


def choose(client_id: str, process_id: str, other_id: str, request: ChooseLinkRequest) -> None:
    """Salva il codice comune scelto dal consulente.

    Raises:
        ProcessNotFound: uno dei due processi non c'e'.
        UnknownChoice: una colonna non c'e' nel suo file.
    """
    one, other = _two(client_id, process_id, other_id)
    columns = (request.column, request.other_column) if request.column and request.other_column else None
    if columns is not None:
        for name, used in zip(columns, (one, other), strict=True):
            if name not in used.log.columns:
                raise UnknownChoice(f"Il file «{used.log.titled()}» non ha la colonna «{name}».")
    if not storage.save_link_choice(one.log.id, other.log.id, columns):
        raise ProcessNotFound(process_id)


def reset(client_id: str, process_id: str, other_id: str) -> None:
    """Torna al codice riconosciuto dai valori. Raises: ``ProcessNotFound``."""
    one, other = _two(client_id, process_id, other_id)
    storage.forget_link_choice(one.log.id, other.log.id)


def rejoin(client_id: str, process_id: str, other_id: str) -> None:
    """Toglie «non sono collegati», se il consulente l'aveva detto; un codice comune scelto da lui resta."""
    try:
        one, other = _two(client_id, process_id, other_id)
    except ProcessNotFound:
        return
    chosen, columns = _choice(one.log, other.log, storage.link_choices([one.log.id, other.log.id]))
    if chosen and columns is None:
        storage.forget_link_choice(one.log.id, other.log.id)


def cases(
    client_id: str, process_id: str, other_id: str, *, finding: Finding, offset: int, limit: int
) -> LinkedCasesResponse:
    """I casi con quell'esito, una pagina alla volta.

    Raises:
        ProcessNotFound: uno dei due processi non c'e'.
        ValueError: un log non si legge o non e' mappato.
    """
    one, other = _two(client_id, process_id, other_id)
    choices = storage.link_choices([one.log.id, other.log.id])
    chosen, columns = _choice(one.log, other.log, choices)
    if (chosen and columns is None) or _same_cases(one, other):
        return LinkedCasesResponse(total=0, cases=[])
    # Girare pagina non ricalcola niente.
    key = _key(one), _key(other), columns, finding
    found = _cases_kept.get(key)
    if found is None:
        found = links.link_cases(_codes(one, choices), _codes(other, choices), columns=columns, finding=finding)
        _cases_kept.put(key, found, size=len(found) + 1)
    return LinkedCasesResponse(total=len(found), cases=[
        LinkedCaseResponse(
            code=case.code, from_case=case.first_case, from_end=_moment(case.first_end),
            to_case=case.second_case, to_start=_moment(case.second_start),
        )
        for case in found[offset:offset + limit]
    ])


def _two(client_id: str, process_id: str, other_id: str) -> tuple[_Used, _Used]:
    known = {process["id"] for process in list_client_processes(client_id)}
    if process_id == other_id or not {process_id, other_id} <= known:
        raise ProcessNotFound(process_id)
    logs = storage.logs_in_use([process_id, other_id])
    if any(one not in logs or logs[one][0].mapping is None for one in (process_id, other_id)):
        raise ProcessNotFound(process_id)
    return _Used(process_id, *logs[process_id]), _Used(other_id, *logs[other_id])


def _choice(
    one: EventLogResponse, other: EventLogResponse, choices: dict[tuple[str, str], storage.LinkChoice]
) -> tuple[bool, storage.LinkChoice]:
    """Se il consulente ha scelto, e le colonne nell'ordine dei due log."""
    first, second = sorted((one, other), key=lambda log: log.id)
    if (first.id, second.id) not in choices:
        return False, None
    columns = choices[first.id, second.id]
    if columns is None:
        return True, None
    if columns[0] not in first.columns or columns[1] not in second.columns:
        # Il file e' stato riletto con un altro separatore: quelle colonne non ci sono piu'.
        return False, None
    return True, columns if first.id == one.id else (columns[1], columns[0])


def _codes(used: _Used, choices: dict[tuple[str, str], storage.LinkChoice]) -> LogCodes:
    log, file = used.log, used.file
    assert log.mapping is not None
    wanted = tuple(sorted({
        columns[pair.index(log.id)] for pair, columns in choices.items() if columns is not None and log.id in pair
    } & set(log.columns)))
    key = *_key(used), wanted
    codes = _codes_kept.get(key)
    if codes is None:
        codes = workbench.run(file, log.mapping, questions.read_codes, wanted=wanted)
        _codes_kept.put(key, codes, size=len(codes.cases) + sum(map(len, codes.columns.values())))
    return codes


def _key(used: _Used) -> _Key:
    """Lo stesso file letto allo stesso modo da' gli stessi casi."""
    mapping = used.log.mapping
    return used.file.name, used.file.content_hash, used.file.delimiter, used.file.sheet, mapping.model_dump_json() if mapping else None


def _same_cases(one: _Used, other: _Used) -> bool:
    """Lo stesso file, o parti dello stesso log: gli stessi casi, non due processi in fila."""
    sources = [used.log.origin.event_log_id if used.log.origin else used.log.id for used in (one, other)]
    return one.file.content_hash == other.file.content_hash or sources[0] == sources[1]


def _mark_indirect(found: list[ProcessLinkResponse]) -> None:
    """Dagli acquisti ai pagamenti il codice c'e', ma in mezzo passa dal magazzino: non e' una freccia in piu'."""
    clear = {(link.from_process_id, link.to_process_id): link for link in found if link.order == "clear"}
    for (start, stop), link in clear.items():
        for (source, middle), before in clear.items():
            after = clear.get((middle, stop))
            if source == start and after is not None and (
                before.sent.linked >= link.sent.linked * THROUGH_SHARE
                and after.received.linked >= link.received.linked * THROUGH_SHARE
            ):
                link.through = middle
                break


def _fields(link: Link) -> dict:
    fields = asdict(link)
    return {"from_column": fields.pop("first_column"), "to_column": fields.pop("second_column"), **fields}


def _moment(seconds: float | None) -> datetime | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, UTC)
