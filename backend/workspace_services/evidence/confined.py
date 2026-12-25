"""I file caricati si leggono in un processo a parte, che puo' solo leggere (SEC-17).

Un file arriva da fuori: puo' essere costruito per esaurire la memoria (un Excel
di 180 KB ne chiedeva 2,5 GB) o per colpire un difetto della libreria che lo apre.
Qui la libreria gira in un figlio (`confined_child.py`) con un tetto di memoria,
processore, tempo e risposta, senza le password dell'app nell'ambiente. Se il figlio
cade, l'app resta in piedi.

La risposta e' JSON, un valore per riga, mai pickle: un figlio compromesso non deve
poter far eseguire niente a chi lo ha lanciato. A righe, perche' ne' il figlio ne' l'app
tengano in memoria la risposta intera oltre ai dati che ne ricavano.

In produzione tutto questo succede in un container a parte (`backend/reader_service.py`,
SEC-21), senza segreti e senza rete verso i database: `read` gli manda il file. Senza
`file_reader_url`, in sviluppo, il figlio parte qui e i soli confini sono i limiti.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Literal

from backend.private_logs import Plain
from backend.workspace_services.evidence.canonical import SourceUnreadable

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

Task = Literal["check", "needs_ocr", "source", "document", "event_log", "large_event_log"]

# Le misure che lo giustificano stanno in docs/deployment-and-tenancy.md, "File caricati".
MEMORY_BYTES: dict[Task, int] = {
    "check": 384 * 1024 * 1024,
    "needs_ocr": 384 * 1024 * 1024,
    "source": 384 * 1024 * 1024,
    "event_log": 384 * 1024 * 1024,
    # docling-core tiene circa 8 KB per ogni cella di tabella.
    "document": 768 * 1024 * 1024,
    # Fino a 200 MB di CSV: i byte del file piu' le copie di chi ne riconosce la codifica.
    "large_event_log": 640 * 1024 * 1024,
}
CPU_SECONDS = 45
WALL_SECONDS = 90
ANSWER_BYTES = 64 * 1024 * 1024
#: Oltre, un event log ha limiti suoi: la sua risposta e' il file stesso, riscritto in JSON.
USUAL_FILE_BYTES = 25 * 1024 * 1024
LARGE_FILE_BYTES = 200 * 1024 * 1024
LARGE_ANSWER_BYTES = 512 * 1024 * 1024
_ANSWER_LINES_PER_NOTICE = 20

# Come si parlano l'app e il container dei file (`backend/reader_service.py`).
OPTIONS_HEADER = "x-delir-options"
REFUSED_STATUS = 422
# Il turno in fila, la lettura, e un margine per mandare il file e la risposta.
SERVICE_SECONDS = 2 * WALL_SECONDS + 30

TOO_COMPLEX = "Il file è troppo grande o complesso da leggere. Dividilo in più file e ricaricali."
INTERRUPTED = "La lettura del file si è interrotta. Riprova tra poco."
_NOT_READABLE = "Il file non può essere letto: potrebbe essere danneggiato."

# I codici di uscita con cui il figlio dice perche' non ha risposto.
EXIT_REFUSED = 10
EXIT_LIMIT = 11
EXIT_BROKEN = 12

_ROOT = Path(__file__).resolve().parents[3]
_CHILD = "backend.workspace_services.evidence.confined_child"
# Una lettura alla volta: la memoria del container ne prevede una
# (ops/docker-compose.prod.yml). I controlli brevi del caricamento hanno la loro
# fila, cosi' chi carica un file non aspetta la lettura di un altro.
_READING = threading.BoundedSemaphore(1)
_CHECKING = threading.BoundedSemaphore(1)


class ReaderInterrupted(RuntimeError):
    """La lettura non e' finita per colpa della macchina, non del file: si puo' riprovare."""


def answer_limit(task: Task) -> int:
    return LARGE_ANSWER_BYTES if task == "large_event_log" else ANSWER_BYTES


def read(
    task: Task, payload: bytes, *, on_progress: Callable[[float], None] | None = None, **options: str | None
) -> Iterator[Any]:
    """Esegue una lettura nel processo a parte e ne restituisce i valori, uno alla volta.

    ``on_progress`` riceve la quota di valori gia' scorsi, da 0 a 1.

    Quando ritorna la lettura e' gia' finita: gli errori escono qui, non scorrendo i valori.

    Raises:
        SourceUnreadable: Il file va rifiutato, con il motivo; riprovare non cambia l'esito.
        ReaderInterrupted: Il processo e' stato fermato da fuori o non ha finito in tempo.
    """
    # Qui e non in testa: il figlio e il container dei file non leggono le impostazioni dell'app.
    from backend.settings import settings

    if settings.file_reader_url:
        return _values(_ask_service(settings.file_reader_url, task, payload, options), on_progress)
    return _values(read_here(task, payload, options), on_progress)


def read_here(task: Task, payload: bytes, options: dict[str, str | None]) -> IO[bytes]:
    """La lettura in un figlio di questo processo: la risposta ancora da interpretare, da chiudere."""
    slots = _CHECKING if task == "check" else _READING
    if not slots.acquire(timeout=WALL_SECONDS):
        raise ReaderInterrupted(INTERRUPTED)
    try:
        return _run(task, payload, options)
    finally:
        slots.release()


def _run(task: Task, payload: bytes, options: dict[str, str | None]) -> IO[bytes]:
    # Su file e non su pipe: la dimensione la ferma il sistema (RLIMIT_FSIZE) prima
    # che la risposta entri nella memoria dell'app.
    answer = tempfile.TemporaryFile()  # noqa: SIM115 - lo chiude `_values`, o qui sotto
    try:
        with tempfile.TemporaryFile() as reason:
            _launch(task, payload, options, answer, reason)
    except BaseException:
        answer.close()
        raise
    return answer


def _ask_service(
    base: str, task: Task, payload: bytes, options: dict[str, str | None],
    transport: httpx.BaseTransport | None = None,
) -> IO[bytes]:
    """La stessa lettura, chiesta al container dei file."""
    # Qui e non in cima: il figlio importa questo modulo, e a lui la rete non serve.
    import httpx

    answer = tempfile.TemporaryFile()  # noqa: SIM115 - lo chiude `_values`, o qui sotto
    try:
        with (
            httpx.Client(timeout=SERVICE_SECONDS, trust_env=False, transport=transport) as client,
            client.stream(
                "POST", f"{base.rstrip('/')}/read/{task}", content=payload,
                headers={OPTIONS_HEADER: json.dumps(options)},
            ) as response,
        ):
            if response.status_code == REFUSED_STATUS:
                raise SourceUnreadable(_reason(response))
            if response.status_code != 200:
                logger.warning("container dei file: %s risponde %s", Plain(task), response.status_code)
                raise ReaderInterrupted(INTERRUPTED)
            # Il container ha gia' il suo tetto; se e' compromesso non deve riempire l'app. `iter_raw`:
            # una risposta compressa si espanderebbe in memoria prima di essere misurata.
            for chunk in response.iter_raw():
                if answer.tell() + len(chunk) > answer_limit(task):
                    raise SourceUnreadable(TOO_COMPLEX)
                answer.write(chunk)
        return answer
    except httpx.HTTPError as exc:
        answer.close()
        logger.warning("container dei file: %s non risponde (%s)", Plain(task), type(exc).__name__)
        raise ReaderInterrupted(INTERRUPTED) from exc
    except BaseException:
        answer.close()
        raise


def _reason(response: httpx.Response) -> str:
    said = b""
    for chunk in response.iter_raw():
        said += chunk
        if len(said) > 64 * 1024:
            return _NOT_READABLE
    try:
        return str(json.loads(said)["reason"])[:2_000]
    except (ValueError, KeyError, TypeError):
        return _NOT_READABLE


def _values(answer: IO[bytes], on_progress: Callable[[float], None] | None = None) -> Iterator[Any]:
    with answer:
        size = answer.seek(0, os.SEEK_END)
        answer.seek(0)
        for position, line in enumerate(answer):
            if on_progress is not None and position % _ANSWER_LINES_PER_NOTICE == 0:
                on_progress(answer.tell() / size)
            yield json.loads(line)


def _launch(task: Task, payload: bytes, options: dict[str, str | None], answer: IO[bytes], reason: IO[bytes]) -> None:
    try:
        done = subprocess.run(  # noqa: S603 - comando fisso, il file passa da stdin
            [sys.executable, "-m", _CHILD, task, json.dumps(options)],
            input=payload,
            stdout=answer,
            stderr=reason,
            cwd=_ROOT,
            env=_environment(),
            timeout=WALL_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ReaderInterrupted(INTERRUPTED) from exc
    if done.returncode == 0 and answer.seek(0, os.SEEK_END) <= answer_limit(task):
        return
    if done.returncode == EXIT_REFUSED:
        raise SourceUnreadable(_last_word(reason))
    if done.returncode in (0, EXIT_LIMIT) or _stopped_by_limit(done.returncode):
        raise SourceUnreadable(TOO_COMPLEX)
    broken = done.returncode == EXIT_BROKEN
    # Se si e' rotto sul file, il figlio scrive solo la classe dell'errore. In ogni altro
    # caso stderr puo' citare il contenuto, e nel log va solo il codice di uscita.
    logger.warning(
        "lettore isolato %s: uscita %s %s",
        Plain(task), done.returncode, _last_word(reason) if broken else "",
    )
    if broken or (done.returncode < 0 and -done.returncode != _signal("SIGKILL")):
        # Un errore della libreria, o una sua caduta: succederebbe di nuovo.
        raise SourceUnreadable(_NOT_READABLE)
    # Il sistema lo ha fermato perche' manca memoria a tutto il container, il disco e'
    # pieno, Python non e' partito: il file non c'entra.
    raise ReaderInterrupted(INTERRUPTED)


def _last_word(reason: IO[bytes]) -> str:
    """Il motivo scritto dal figlio: l'ultima riga, perche' prima possono scriverci le librerie."""
    reason.seek(max(0, reason.seek(0, os.SEEK_END) - 64 * 1024))
    return str(json.loads(reason.read().splitlines()[-1]))


def _environment() -> dict[str, str]:
    """Solo cio' che serve a far partire Python: nessuna password arriva al figlio."""
    keep = ("PATH", "SYSTEMROOT", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL")
    return {
        **{name: os.environ[name] for name in keep if name in os.environ},
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        # openpyxl importa numpy: un thread per core, 40 MB l'uno, dentro il tetto di memoria.
        "OPENBLAS_NUM_THREADS": "1",
    }


def _signal(name: str) -> int | None:
    import signal

    return getattr(signal, name, None)


def _stopped_by_limit(returncode: int) -> bool:
    return returncode < 0 and -returncode in {
        _signal("SIGXCPU"),
        _signal("SIGXFSZ"),
        # Le librerie native, se il sistema nega memoria, si fermano cosi'.
        _signal("SIGABRT"),
    }
