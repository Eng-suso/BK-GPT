"""Fuori dallo sviluppo i log non contengono testi dei clienti (SEC-25).

Un log non ha un proprietario, non segue la cancellazione dei dati e lo legge chi gestisce
la macchina. Eppure un errore di Postgres riporta i valori della riga, uno di Pydantic
l'input rifiutato, Mem0 il ricordo che sta salvando: basta un `exc_info=True` e
un'intervista finisce su disco.

La regola sta in un punto solo, dove nasce ogni riga di log, e vale anche per il codice che
non e' nostro:

- di un'eccezione restano il tipo e il percorso nel codice, mai il messaggio;
- di un argomento restano numeri, id e nomi tecnici; un testo diventa la sua lunghezza;
- delle librerie resta chi ha scritto e da dove, non cosa.

Chi deve scrivere un testo che sa innocuo (misure, configurazione) lo passa in `Plain`.
In sviluppo non cambia niente: li' il messaggio intero serve.
"""

from __future__ import annotations

import logging
import re
import threading
import traceback
import warnings
from collections.abc import Mapping
from types import TracebackType
from typing import Any

_OURS = ("backend", "scripts", "uvicorn", "__main__")
_TECHNICAL = re.compile(r"[\w:./@+-]{0,120}")

logger = logging.getLogger(__name__)

_new_record = logging.getLogRecordFactory()


class Plain(str):
    """Un testo che chi scrive il log garantisce senza contenuti del cliente."""


def keep_customer_text_out() -> None:
    """Da chiamare all'avvio di un processo vero. Chiamarla due volte non cambia niente."""
    logging.setLogRecordFactory(_record)
    warnings.formatwarning = _warning
    threading.excepthook = _dead_thread


def _record(*args: Any, **kwargs: Any) -> logging.LogRecord:
    record = _new_record(*args, **kwargs)
    if record.exc_info:
        record.exc_text = _trace(record.exc_info[1])
        record.exc_info = None
    if record.name == "uvicorn.access":
        # (indirizzo, metodo, percorso, versione, esito): la ricerca scritta dopo `?` e' un testo.
        if isinstance(record.args, tuple):
            record.args = tuple(
                arg.partition("?")[0] if isinstance(arg, str) else arg for arg in record.args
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
    return said if _TECHNICAL.fullmatch(said) else f"<testo, {len(said)} caratteri>"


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


def _warning(
    message: Warning | str, category: type[Warning], filename: str, lineno: int, line: str | None = None
) -> str:
    return f"{filename}:{lineno}: {category.__name__}\n"
