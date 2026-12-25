"""Il processo che legge un file caricato: lo lancia solo `confined.read`.

Prende il file da stdin e scrive su stdout la risposta: un valore JSON per riga. I limiti se li mette
da solo prima di toccare il file; `resource` non esiste su Windows, dove resta il
tetto di tempo messo da chi lancia.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, cast

from backend.workspace_services.evidence.canonical import (
    MAX_EXTRACTED_CHARACTERS,
    TOO_MUCH_TEXT,
    CanonicalSource,
    SourceUnreadable,
)
from backend.workspace_services.evidence.confined import (
    EXIT_BROKEN,
    EXIT_LIMIT,
    EXIT_REFUSED,
    MEMORY_BYTES,
    ReaderInterrupted,
    Task,
    answer_limit,
    cpu_seconds,
)

# Un codice che chi lancia non riconosce vuol dire "non e' colpa del file".
_EXIT_MACHINE = 13


class _AnswerNotWritten(Exception):
    """Non si riesce a scrivere la risposta: `__cause__` dice se e' troppo grande o manca disco."""


def _check(payload: bytes, extension: str) -> Iterator[Any]:
    if extension == ".pdf":
        from backend.workspace_services.evidence.pdf import check_pdf

        check_pdf(payload)
    else:
        from backend.workspace_services.evidence.ooxml import check_ooxml_archive

        check_ooxml_archive(payload, extension)
    return iter(())


def _needs_ocr(payload: bytes) -> Iterator[Any]:
    from backend.workspace_services.evidence.pdf import needs_ocr

    yield needs_ocr(payload)


def _source(payload: bytes, extension: str) -> Iterator[Any]:
    return _parsed(*_text_and_evidence(payload, extension))


def _document(payload: bytes, format: str) -> Iterator[Any]:
    """`payload` e' la risposta di docling-serve, non il file: anche quella nasce da un file ostile."""
    from backend.workspace_services.evidence.documents import read_conversion

    return _parsed(*read_conversion(payload, format=format))


def _parsed(text: str, evidence: CanonicalSource) -> Iterator[Any]:
    """Prima il testo e la descrizione della fonte, poi una riga per porzione."""
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        raise SourceUnreadable(TOO_MUCH_TEXT)
    yield text
    yield evidence.head_to_dict()
    yield from (segment.to_dict() for segment in evidence.segments)


def _text_and_evidence(payload: bytes, extension: str) -> tuple[str, CanonicalSource]:
    if extension == ".xlsx":
        from backend.workspace_services.evidence.xlsx import parse_xlsx, render_text

        evidence = parse_xlsx(payload)
        return render_text(evidence), evidence
    from backend.workspace_services.evidence.plaintext import read_text_source

    return read_text_source(payload, extension)


def _event_log(
    payload: bytes, filename: str, delimiter: str | None = None, sheet: str | None = None, compact: str | None = None
) -> Iterator[Any]:
    from backend.eventlog.compact import Compact
    from backend.eventlog.readers import stream_values

    # Quanto pesa l'originale qui non serve: si scorre finche' ce n'e'.
    return stream_values(filename, Compact(payload, 0) if compact else payload, delimiter, sheet)


def _workbook(payload: bytes, rows: str) -> Iterator[Any]:
    from backend.eventlog.readers import sheet_heads

    return sheet_heads(payload, int(rows))


_TASKS: dict[str, Callable[..., Iterator[Any]]] = {
    "check": _check,
    "needs_ocr": _needs_ocr,
    "source": _source,
    "document": _document,
    "event_log": _event_log,
    "large_event_log": _event_log,
    "workbook": _workbook,
    "large_workbook": _workbook,
}


def _apply_limits(memory: int, answer: int, cpu: int) -> None:
    try:
        import resource
    except ImportError:
        return
    if sys.platform == "linux":
        # Se manca memoria a tutto il container, il sistema ferma questo processo e non l'app.
        with contextlib.suppress(OSError):
            Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    for limit, value in (
        (resource.RLIMIT_DATA, memory),
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_FSIZE, answer),
        (resource.RLIMIT_CORE, 0),
    ):
        soft, hard = resource.getrlimit(limit)
        # Un limite gia' piu' stretto, messo da chi gestisce la macchina, resta.
        if soft == resource.RLIM_INFINITY or value < soft:
            resource.setrlimit(limit, (value, hard))


def _answer(values: Iterable[Any]) -> None:
    out = sys.stdout.buffer
    for value in values:
        # In JSON un a capo dentro un valore e' sempre "\\n": una riga resta un valore.
        line = json.dumps(value, ensure_ascii=False).encode("utf-8", "surrogatepass")
        try:
            out.write(line + b"\n")
        except OSError as exc:
            raise _AnswerNotWritten from exc
    try:
        out.flush()
    except OSError as exc:
        raise _AnswerNotWritten from exc


def _explain(reason: str) -> None:
    """Una riga sola, in JSON: un nome di colonna nel motivo puo' contenere un a capo."""
    os.write(2, b"\n" + json.dumps(reason[:2_000]).encode("ascii") + b"\n")


def main() -> int:
    task, options = cast(Task, sys.argv[1]), json.loads(sys.argv[2])
    _apply_limits(MEMORY_BYTES[task], answer_limit(task), cpu_seconds(task))
    try:
        _answer(_TASKS[task](sys.stdin.buffer.read(), **options))
    except SourceUnreadable as exc:
        _explain(str(exc))
        return EXIT_REFUSED
    except ReaderInterrupted:
        return _EXIT_MACHINE
    # Due clausole e non una tupla: costruirla chiede memoria, e qui puo' non essercene piu'.
    except MemoryError:
        return EXIT_LIMIT
    except RecursionError:
        return EXIT_LIMIT
    except _AnswerNotWritten as exc:
        too_big = isinstance(exc.__cause__, OSError) and exc.__cause__.errno == errno.EFBIG
        return EXIT_LIMIT if too_big else _EXIT_MACHINE
    except Exception as exc:  # noqa: BLE001 - il file e' rotto in un modo che la libreria non prevede
        # Solo il tipo: il messaggio puo' citare il contenuto del file.
        _explain(type(exc).__name__)
        return EXIT_BROKEN
    return 0


if __name__ == "__main__":  # pragma: no cover - parte in un processo a parte
    try:
        code = main()
    except MemoryError:
        # A memoria finita puo' mancare anche quella per gestire l'errore dentro `main`:
        # resta un file troppo grande, non un guasto da riprovare.
        code = EXIT_LIMIT
    # Subito, senza la chiusura di Python: riproverebbe a scrivere cio' che non e' entrato.
    os._exit(code)
