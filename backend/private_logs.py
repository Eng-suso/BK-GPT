"""Fuori dallo sviluppo i log non contengono testi dei clienti (SEC-25).

Un log non ha un proprietario, non segue la cancellazione dei dati e lo legge chi gestisce
la macchina. Eppure un errore di Postgres riporta i valori della riga, uno di Pydantic
l'input rifiutato, Mem0 il ricordo che sta salvando: basta un `exc_info=True` e
un'intervista finisce su disco.

La regola sta in un punto solo, dove nasce ogni riga di log, e vale anche per il codice che
non e' nostro:

- di un'eccezione restano il tipo e il percorso nel codice, mai il messaggio;
- di un argomento restano numeri, UUID e nomi del codice (`tool_name`, `ValueError`). Una
  parola sola potrebbe essere un cognome, e l'id di un progetto contiene il suo nome:
  diventano un'impronta (`#1f3a…`), che si ritrova da chi conosce l'id. Un testo diventa
  la sua lunghezza;
- delle librerie resta chi ha scritto e da dove, non cosa.

Chi deve scrivere un testo che sa innocuo (misure, configurazione) lo passa in `Plain`.
Si accende da solo importando `backend.settings`, quindi in ogni processo che le usa; in
sviluppo resta spento: li' il messaggio intero serve.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sys
import threading
import traceback
import warnings
from collections.abc import Iterable, Mapping
from types import TracebackType
from typing import Any

_OURS = ("backend", "scripts", "__main__")
#: Scrivono solo di se' (avvio, richieste, migrazioni); i percorsi si puliscono a parte.
_KNOWN = ("uvicorn", "alembic")
_CODE_WORD = re.compile(
    r"|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32,64}"  # id e impronte
    r"|[0-9][0-9:.TZ+-]*"  # numeri e date
    r"|[A-Z]\w*(Error|Exception|Timeout|Interrupted|Refused|Blocked)"
    r"|[a-z0-9]+(_[a-z0-9]+)+"
)
#: Le parole fisse delle rotte (`learn_routes`): il resto di un percorso e' un id.
_route_words: set[str] = set()

logger = logging.getLogger(__name__)

_new_record = logging.getLogRecordFactory()


class Plain(str):
    """Un testo che chi scrive il log garantisce senza contenuti del cliente."""


def keep_customer_text_out() -> None:
    """Da chiamare all'avvio di un processo vero. Chiamarla due volte non cambia niente."""
    logging.setLogRecordFactory(_record)
    warnings.formatwarning = _warning
    threading.excepthook = _dead_thread
    sys.excepthook = _dead_process


def learn_routes(paths: Iterable[str]) -> None:
    _route_words.update(part for path in paths for part in path.split("/") if "{" not in part)


def _record(*args: Any, **kwargs: Any) -> logging.LogRecord:
    record = _new_record(*args, **kwargs)
    if record.exc_info:
        record.exc_text = _trace(record.exc_info[1])
        record.exc_info = None
    if record.name.startswith(_KNOWN):
        if isinstance(record.args, tuple):
            record.args = tuple(
                _path(arg) if isinstance(arg, str) and arg.startswith("/") else arg
                for arg in record.args
            )
        return record
    if not record.name.startswith(_OURS) or not isinstance(record.msg, str):
        record.msg = f"messaggio omesso ({record.filename}:{record.lineno})"
        record.args = ()
    elif isinstance(record.args, Mapping):
        record.args = {key: _harmless(value) for key, value in record.args.items()}
    elif record.args:
        record.args = tuple(_harmless(value) for value in record.args)
    return record


def _harmless(value: object) -> object:
    if value is None or isinstance(value, (int, float, Plain)):
        return value
    if isinstance(value, BaseException):
        return type(value).__name__
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return f"<{len(value)} elementi>"
    said = str(value)
    if _CODE_WORD.fullmatch(said):
        return said
    return f"<testo, {len(said)} caratteri>" if re.search(r"\s", said) else _fingerprint(said)


def _fingerprint(word: str) -> str:
    return "#" + hashlib.sha256(word.encode("utf-8", "replace")).hexdigest()[:12]


def _path(asked: str) -> str:
    """Il percorso di una richiesta: senza la ricerca dopo `?`, e gli id con un nome dentro."""
    return "/".join(
        part if part in _route_words or _CODE_WORD.fullmatch(part) else _fingerprint(part)
        for part in asked.partition("?")[0].split("/")
    )


def _trace(error: BaseException | None) -> str:
    lines: list[str] = []
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        lines += [type(error).__name__, *_frames(error.__traceback__)]
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return "\n".join(lines)


def _frames(trace: TracebackType | None) -> list[str]:
    return [f"  {frame.filename}:{frame.lineno} {frame.name}" for frame in traceback.extract_tb(trace)]


def _dead_thread(args: threading.ExceptHookArgs) -> None:
    logger.error("un thread si e' interrotto", exc_info=args.exc_value)


def _dead_process(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
    # Un `RuntimeError` senza un'altra causa e' nostro e parla di configurazione: chi avvia
    # deve leggerlo. Uno che ne avvolge un altro puo' citarlo.
    if kind is RuntimeError and error.__cause__ is None and error.__context__ is None:
        sys.__excepthook__(kind, error, trace)
    elif not issubclass(kind, Exception):
        sys.__excepthook__(kind, error, trace)
    else:
        print(_trace(error), file=sys.stderr)


def _warning(
    message: Warning | str, category: type[Warning], filename: str, lineno: int, line: str | None = None
) -> str:
    return f"{filename}:{lineno}: {category.__name__}\n"
