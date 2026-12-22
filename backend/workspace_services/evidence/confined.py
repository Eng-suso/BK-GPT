"""I file caricati si leggono in un processo a parte, che puo' solo leggere (SEC-17).

Un file arriva da fuori: puo' essere costruito per esaurire la memoria (un Excel
di 180 KB ne chiedeva 2,5 GB) o per colpire un difetto della libreria che lo apre.
Qui la libreria gira in un figlio (`confined_child.py`) con un tetto di memoria,
processore, tempo e risposta, senza le password dell'app nell'ambiente. Se il figlio
cade, l'app resta in piedi.

La risposta e' JSON, un valore per riga, mai pickle: un figlio compromesso non deve
poter far eseguire niente a chi lo ha lanciato. A righe, perche' ne' il figlio ne' l'app
tengano in memoria la risposta intera oltre ai dati che ne ricavano.

Il figlio ha lo stesso utente e la stessa rete dell'app: i limiti fermano un file
che esaurisce le risorse, non sostituiscono l'isolamento del container (SEC-21).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any, Literal

from backend.workspace_services.evidence.canonical import SourceUnreadable

logger = logging.getLogger(__name__)

Task = Literal["check", "needs_ocr", "source", "document", "event_log"]

# Le misure che lo giustificano stanno in docs/deployment-and-tenancy.md, "File caricati".
MEMORY_BYTES: dict[Task, int] = {
    "check": 384 * 1024 * 1024,
    "needs_ocr": 384 * 1024 * 1024,
    "source": 384 * 1024 * 1024,
    "event_log": 384 * 1024 * 1024,
    # docling-core tiene circa 8 KB per ogni cella di tabella.
    "document": 768 * 1024 * 1024,
}
CPU_SECONDS = 45
WALL_SECONDS = 90
ANSWER_BYTES = 64 * 1024 * 1024

TOO_COMPLEX = "Il file è troppo grande o complesso da leggere. Dividilo in più file e ricaricali."
INTERRUPTED = "La lettura del file si è interrotta. Riprova tra poco."
_NOT_READABLE = "Il file non può essere letto: potrebbe essere danneggiato."

# I codici di uscita con cui il figlio dice perche' non ha risposto.
EXIT_REFUSED = 10
EXIT_LIMIT = 11
EXIT_BROKEN = 12

_ROOT = Path(__file__).resolve().parents[3]
_CHILD = "backend.workspace_services.evidence.confined_child"
# Una lettura alla volta: la memoria e' quella del container dell'app, che ne prevede
# una (ops/docker-compose.prod.yml). I controlli brevi del caricamento hanno la loro
# fila, cosi' chi carica un file non aspetta la lettura di un altro.
_READING = threading.BoundedSemaphore(1)
_CHECKING = threading.BoundedSemaphore(1)


class ReaderInterrupted(RuntimeError):
    """La lettura non e' finita per colpa della macchina, non del file: si puo' riprovare."""


def read(task: Task, payload: bytes, **options: str | None) -> Iterator[Any]:
    """Esegue una lettura nel processo a parte e ne restituisce i valori, uno alla volta.

    Quando ritorna la lettura e' gia' finita: gli errori escono qui, non scorrendo i valori.

    Raises:
        SourceUnreadable: Il file va rifiutato, con il motivo; riprovare non cambia l'esito.
        ReaderInterrupted: Il processo e' stato fermato da fuori o non ha finito in tempo.
    """
    slots = _CHECKING if task == "check" else _READING
    if not slots.acquire(timeout=WALL_SECONDS):
        raise ReaderInterrupted(INTERRUPTED)
    try:
        return _run(task, payload, options)
    finally:
        slots.release()


def _run(task: Task, payload: bytes, options: dict[str, str | None]) -> Iterator[Any]:
    # Su file e non su pipe: la dimensione la ferma il sistema (RLIMIT_FSIZE) prima
    # che la risposta entri nella memoria dell'app.
    answer = tempfile.TemporaryFile()  # noqa: SIM115 - lo chiude `_values`, o qui sotto
    try:
        with tempfile.TemporaryFile() as reason:
            _launch(task, payload, options, answer, reason)
    except BaseException:
        answer.close()
        raise
    return _values(answer)


def _values(answer: IO[bytes]) -> Iterator[Any]:
    with answer:
        answer.seek(0)
        for line in answer:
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
    if done.returncode == 0 and answer.seek(0, os.SEEK_END) <= ANSWER_BYTES:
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
        task, done.returncode, _last_word(reason) if broken else "",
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
