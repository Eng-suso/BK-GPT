"""Dove si leggono e si calcolano gli event log grandi: un processo a parte.

Un export da un milione di righe occupa oltre un gigabyte e una decina di secondi di
calcolo. Dentro il server terrebbe fermi tutti gli altri, e la memoria non tornerebbe
piu' indietro. Qui invece:

- il calcolo gira in un processo figlio, che il server non aspetta;
- il figlio tiene pronto **l'ultimo** log letto: la domanda successiva sullo stesso
  file non lo rilegge;
- se il figlio muore (memoria finita) il server resta in piedi e lo dice;
- i log aperti insieme sono uno su 16 GB e due su 32 (``limits.LogLimits.open_logs``);
- dopo ``IDLE_SECONDS`` senza domande il figlio si chiude e la memoria si libera.

I file sotto ``INLINE_BYTES`` si leggono sul posto: accendere un processo costerebbe
piu' del calcolo. Gli ultimi restano pronti anche qui, e si lasciano andare dopo lo
stesso tempo. Il lavoro e' la stessa funzione nei due casi.

Il figlio non apre il database e non conosce i tenant: riceve i byte da chi ha gia'
controllato che il log appartiene a chi lo chiede. Non apre nemmeno il file: lo legge il
lettore isolato dei file caricati (``evidence/confined.py``), che dura una lettura sola e
non vede i log degli altri; qui arrivano gia' righe di testo.
"""

from __future__ import annotations

import contextlib
import gc
import itertools
import multiprocessing
import os
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field, replace
from multiprocessing.sharedctypes import SynchronizedArray
from pathlib import Path
from typing import Any, Literal

from backend.eventlog import limits
from backend.eventlog.compact import Content
from backend.eventlog.cycles import without_cycle_collector
from backend.eventlog.mapping import ColumnMapping, QualityReport, apply_mapping
from backend.eventlog.model import EventLog
from backend.eventlog.readers import Table, read_table, read_uploaded_table
from backend.eventlog.recent import Recent
from backend.eventlog.workbook import opened_size

INLINE_BYTES = 4 * 1024 * 1024
IDLE_SECONDS = 600.0
#: Quante volte riparte un lavoro che aspettava dietro a uno finito male.
_ATTEMPTS = 3

Stage = Literal["waiting", "reading", "checking", "measuring"]
#: Fasi del lavoro nell'ordine, con la quota di tempo a cui ognuna comincia (misurata su 1,6 milioni di righe).
_STAGES: tuple[tuple[Stage, float], ...] = (("waiting", 0.0), ("reading", 0.0), ("checking", 0.15), ("measuring", 0.7))


class WorkbenchLost(RuntimeError):
    """Il processo dei log grandi si e' chiuso a meta': di solito e' finita la memoria."""

    def __init__(self) -> None:
        super().__init__("L'analisi si è interrotta: il file è troppo grande per la memoria disponibile. Riprova più tardi.")


@dataclass(frozen=True, slots=True)
class LogFile:
    """Un file da leggere. ``load`` da' i byte solo se servono."""

    name: str
    content_hash: str
    byte_size: int
    delimiter: str | None
    load: Callable[[], Content]
    #: Il foglio di un Excel; ``None`` = il primo con dei dati.
    sheet: str | None = None
    #: Gli eventi ammessi, per un file che arriva ora: uno gia' conservato si apre sempre.
    max_rows: int | None = None


@dataclass(frozen=True, slots=True)
class Prepared:
    """Un file gia' letto e, se c'e' un mapping, i suoi eventi."""

    table: Table
    mapping: ColumnMapping | None = None
    log: EventLog | None = None
    quality: QualityReport | None = None
    #: Risposte gia' date su questi eventi: durano quanto il log resta letto.
    answers: dict[tuple, Any] = field(default_factory=dict)

    def mapped(self) -> tuple[EventLog, ColumnMapping, QualityReport]:
        assert self.log is not None and self.mapping is not None and self.quality is not None
        return self.log, self.mapping, self.quality


@dataclass(frozen=True, slots=True)
class Progress:
    stage: Stage
    share: float


_FileKey = tuple[str, str, str | None, str | None]


def _key(file: LogFile) -> _FileKey:
    return file.name, file.content_hash, file.delimiter, file.sheet


def is_large(name: str, byte_size: int) -> bool:
    """Se il file si legge nel processo a parte."""
    return opened_size(name, byte_size) > INLINE_BYTES


# --------------------------------------------------------------------------- #
# Dal server
# --------------------------------------------------------------------------- #


class _Workbench:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pool: ProcessPoolExecutor | None = None
        self._progress: SynchronizedArray | None = None
        self._running = 0
        self._closing: threading.Timer | None = None

    def run(self, file: LogFile, mapping: ColumnMapping | None, work: Callable[..., Any], kwargs: dict[str, Any],
            ticket: int) -> Any:
        key = _key(file)
        spec = mapping.model_dump_json() if mapping is not None else None
        for left in reversed(range(_ATTEMPTS)):
            pool, progress = self._enter()
            try:
                answer = pool.submit(_serve, ticket, key, file.max_rows, spec, None, work, kwargs).result()
                if answer is _NOT_HELD:
                    answer = pool.submit(_serve, ticket, key, file.max_rows, spec, file.load(), work, kwargs).result()
                return answer
            except BrokenProcessPool as exc:
                self._drop(pool)
                # Il processo e' caduto sul lavoro di un altro: questo aspettava e riparte in un processo nuovo.
                if progress[0] == ticket or not left:
                    raise WorkbenchLost from exc
            finally:
                self._leave()
        raise AssertionError("l'ultimo tentativo risponde o solleva")

    def progress(self, ticket: int) -> Progress | None:
        """``None`` se questo processo sta lavorando ad altro."""
        state = self._progress
        if state is None:
            return None
        with state.get_lock():
            current, stage, share = state[0], int(state[1]), state[2]
        return Progress(_STAGES[stage][0], share) if current == ticket else None

    def close(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    def _enter(self) -> tuple[ProcessPoolExecutor, SynchronizedArray]:
        with self._lock:
            self._running += 1
            if self._closing is not None:
                self._closing.cancel()
                self._closing = None
            if self._pool is None:
                # spawn: il server ha thread e connessioni aperte, che un fork copierebbe a meta'.
                context = multiprocessing.get_context("spawn")
                self._progress = context.Array("d", 3)
                self._pool = ProcessPoolExecutor(1, mp_context=context, initializer=_start, initargs=(self._progress,))
            assert self._progress is not None
            return self._pool, self._progress

    def _leave(self) -> None:
        with self._lock:
            self._running -= 1
            if self._running == 0 and self._pool is not None:
                self._closing = threading.Timer(IDLE_SECONDS, self._close_if_idle)
                self._closing.daemon = True
                self._closing.start()

    def _close_if_idle(self) -> None:
        # Un solo passo: una domanda arrivata in mezzo troverebbe il processo che si chiude.
        with self._lock:
            if self._running or self._pool is None:
                return
            pool, self._pool = self._pool, None
        pool.shutdown(wait=False)

    def _drop(self, pool: ProcessPoolExecutor) -> None:
        with self._lock:
            if self._pool is pool:
                self._pool = None
        pool.shutdown(wait=False, cancel_futures=True)


class _Benches:
    """I processi dei log grandi. Un log torna sempre nel processo che lo ha gia' letto.

    Con un processo solo due consulenti su due log grandi se lo toglierebbero a ogni schermata, e ognuno
    aspetterebbe la rilettura del suo.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._benches = [_Workbench() for _ in range(limits.current().open_logs)]
        #: Per ogni processo il log che gli e' stato dato per ultimo, dal processo usato meno di recente.
        self._logs: OrderedDict[int, tuple[str, str, str | None] | None] = OrderedDict.fromkeys(range(len(self._benches)))

    def of(self, file: LogFile) -> _Workbench:
        wanted = (file.name, file.content_hash, file.sheet)
        with self._lock:
            position = next((at for at, held in self._logs.items() if held == wanted), next(iter(self._logs)))
            self._logs[position] = wanted
            self._logs.move_to_end(position)
        return self._benches[position]

    def progress(self, ticket: int) -> Progress:
        return next((found for bench in self._benches if (found := bench.progress(ticket))), Progress("waiting", 0.0))

    def close(self) -> None:
        for bench in self._benches:
            bench.close()


_benches = _Benches()
#: I file piccoli letti e mappati per ultimi. Uno da 4 MB ne occupa circa 45: con la sua tabella, al massimo tre log.
_small: Recent[Prepared] = Recent(6, idle=IDLE_SECONDS)
_tickets = itertools.count(1)


def ticket() -> int:
    """Il numero con cui seguire l'avanzamento di un lavoro (``run`` e ``progress``)."""
    return next(_tickets)


def progress(number: int) -> Progress:
    return _benches.progress(number)


def close() -> None:
    """Chiude i processi dei log grandi, se ci sono, e lascia andare i piccoli."""
    _benches.close()
    _small.clear()


def run[T](
    file: LogFile, mapping: ColumnMapping | None, work: Callable[..., T], *, follow: int | None = None, **kwargs: Any
) -> T:
    """Esegue ``work(prepared, **kwargs)`` sul file letto e, se c'e' un mapping, mappato.

    ``work`` e i suoi argomenti possono passare a un altro processo: una funzione di
    modulo e dati semplici. ``follow`` e' un numero di ``ticket``, per seguirne l'avanzamento.

    Raises:
        EventLogFileError: il file non si legge come event log.
        MappingError: il mapping cita colonne che il file non ha.
        WorkbenchLost: il processo dei log grandi si e' interrotto.
    """
    if not is_large(file.name, file.byte_size):
        with without_cycle_collector():
            return work(_at_hand(file, mapping), **kwargs)
    return _benches.of(file).run(file, mapping, work, kwargs, follow or ticket())


def aside[T](heavy: bool, work: Callable[..., T], *args: Any) -> T:
    """``work(*args)`` in un processo tutto suo se e' un lavoro grande, sul posto altrimenti. Non tocca i log aperti.

    Raises:
        WorkbenchLost: il processo si e' interrotto.
    """
    if not heavy:
        return work(*args)
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(1, mp_context=context, initializer=_start, initargs=(context.Array("d", 3),)) as pool:
        try:
            return pool.submit(work, *args).result()
        except BrokenProcessPool as exc:
            raise WorkbenchLost from exc


def _at_hand(file: LogFile, mapping: ColumnMapping | None) -> Prepared:
    """Un file piccolo, letto e mappato una volta per tutte le domande che si fanno di seguito."""
    if mapping is None:
        return _read(file)
    return _small.get((*_key(file), mapping.model_dump_json()), lambda: _with_events(_read(file).table, mapping, file.name))


def written(file: LogFile) -> None:
    """Tiene pronto un file piccolo che ha scritto DeliR: non viene da fuori, e si legge senza il processo isolato."""
    if not is_large(file.name, file.byte_size):
        _small.get(_key(file), lambda: Prepared(read_table(file.name, file.load(), file.delimiter, file.sheet)))


def _read(file: LogFile) -> Prepared:
    found = _small.get(_key(file), lambda: Prepared(
        read_uploaded_table(file.name, file.load(), file.delimiter, sheet=file.sheet, max_rows=file.max_rows)
    ))
    # Il separatore riconosciuto e' quello con cui il file verra' richiesto dopo.
    if found.table.delimiter == file.delimiter:
        return found
    return _small.get(_key(replace(file, delimiter=found.table.delimiter)), lambda: found)


def _with_events(table: Table, mapping: ColumnMapping, name: str) -> Prepared:
    log, quality = apply_mapping(table, mapping, source_name=name, on_progress=_report_checking)
    return Prepared(table, mapping, log, quality)


# --------------------------------------------------------------------------- #
# Nel processo figlio
# --------------------------------------------------------------------------- #


class _NotHeld:
    """Il figlio non ha il file: chi chiede lo rimanda con i byte."""

    def __reduce__(self) -> str:
        return "_NOT_HELD"


_NOT_HELD = _NotHeld()


@dataclass(slots=True)
class _Held:
    key: _FileKey | None = None
    spec: str | None = None
    prepared: Prepared | None = None


_held = _Held()
_shared: SynchronizedArray | None = None
_ticket = 0


def _start(shared: SynchronizedArray) -> None:
    global _shared
    _shared = shared
    threading.Thread(target=_leave_with_the_server, daemon=True).start()
    # Se la memoria finisce Linux chiude questo processo, non il server che serve tutti.
    with contextlib.suppress(OSError):
        Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    # Milioni di oggetti che restano: cercare cicli fra loro raddoppia i tempi. Si
    # raccoglie quando un log lascia il posto a un altro.
    gc.disable()


def _leave_with_the_server() -> None:
    """Se il server finisce, anche ucciso di colpo, il figlio non resta orfano con la sua memoria."""
    server = multiprocessing.parent_process()
    if server is not None:
        server.join()
        os._exit(0)


def _serve(
    number: int, key: _FileKey, max_rows: int | None, spec: str | None, payload: Content | None, work: Callable[..., Any], kwargs: dict[str, Any]
) -> Any:
    global _ticket
    _ticket = number
    _report("waiting", 0.0)
    if not _holds(key):
        if payload is None:
            return _NOT_HELD
        _held.key = _held.spec = _held.prepared = None
        gc.collect()
        _report("reading", 0.0)
        name, _, delimiter, sheet = key
        _held.prepared = Prepared(read_uploaded_table(
            name, payload, delimiter, sheet=sheet, max_rows=max_rows, on_progress=_report_reading
        ))
        # Il separatore riconosciuto e' quello con cui il file verra' richiesto dopo.
        _held.key = (name, key[1], _held.prepared.table.delimiter, sheet)
    assert _held.prepared is not None
    if spec is not None and _held.spec != spec:
        table = _held.prepared.table
        _held.prepared, _held.spec = Prepared(table), None
        gc.collect()
        _held.prepared = _with_events(table, ColumnMapping.model_validate_json(spec), key[0])
        _held.spec = spec
    _report("measuring", 0.0)
    return work(_held.prepared, **kwargs)


def _holds(key: _FileKey) -> bool:
    return _held.key == key


def _report(stage: Stage, done: float) -> None:
    if _shared is None:
        return
    names = [name for name, _ in _STAGES]
    position = names.index(stage)
    begins = _STAGES[position][1]
    ends = _STAGES[position + 1][1] if position + 1 < len(_STAGES) else 1.0
    with _shared.get_lock():
        _shared[0], _shared[1], _shared[2] = _ticket, position, begins + (ends - begins) * done


def _report_reading(done: float) -> None:
    _report("reading", done)


def _report_checking(done: float) -> None:
    _report("checking", done)
