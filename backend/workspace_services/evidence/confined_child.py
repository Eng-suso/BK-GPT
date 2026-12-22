"""Il processo che legge un file caricato: lo lancia solo `confined.read`.

Prende il file da stdin e scrive su stdout la risposta: un valore JSON per riga. I limiti se li mette
da solo prima di toccare il file; `resource` non esiste su Windows, dove resta il
tetto di tempo messo da chi lancia.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from backend.workspace_services.evidence.canonical import SourceUnreadable
from backend.workspace_services.evidence.confined import (
    ANSWER_BYTES,
    CPU_SECONDS,
    EXIT_LIMIT,
    EXIT_REFUSED,
    MEMORY_BYTES,
)

_EXIT_BROKEN = 12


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
    """Prima il testo e la descrizione della fonte, poi una riga per porzione."""
    if extension == ".xlsx":
        from backend.workspace_services.evidence.xlsx import parse_xlsx, render_text

        evidence = parse_xlsx(payload)
        yield render_text(evidence)
    else:
        from backend.workspace_services.evidence.plaintext import read_text_source

        text, evidence = read_text_source(payload, extension)
        yield text
    yield evidence.head_to_dict()
    yield from (segment.to_dict() for segment in evidence.segments)


def _event_log(payload: bytes, filename: str, delimiter: str | None) -> Iterator[Any]:
    """Prima l'intestazione, poi una riga per evento."""
    from backend.eventlog.readers import read_table

    table = read_table(filename, payload, delimiter)
    yield {"header": table.header, "delimiter": table.delimiter, "format": table.format}
    yield from table.rows


_TASKS: dict[str, Callable[..., Iterator[Any]]] = {
    "check": _check,
    "needs_ocr": _needs_ocr,
    "source": _source,
    "event_log": _event_log,
}


def _apply_limits() -> None:
    try:
        import resource
    except ImportError:
        return
    if sys.platform == "linux":
        # Se manca memoria a tutto il container, il sistema ferma questo processo e non l'app.
        Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    for limit, value in (
        (resource.RLIMIT_DATA, MEMORY_BYTES),
        (resource.RLIMIT_CPU, CPU_SECONDS),
        (resource.RLIMIT_FSIZE, ANSWER_BYTES),
        (resource.RLIMIT_CORE, 0),
    ):
        soft, hard = resource.getrlimit(limit)
        # Un limite gia' piu' stretto, messo da chi gestisce la macchina, resta.
        if soft == resource.RLIM_INFINITY or value < soft:
            resource.setrlimit(limit, (value, hard))


def _answer(values: Iterable[Any]) -> None:
    for value in values:
        # Solo ASCII: dentro un valore non ci sono a capo, e un carattere spaiato non ferma la scrittura.
        sys.stdout.buffer.write(json.dumps(value).encode("ascii") + b"\n")
    sys.stdout.buffer.flush()


def main() -> int:
    _apply_limits()
    task, options = sys.argv[1], json.loads(sys.argv[2])
    try:
        _answer(_TASKS[task](sys.stdin.buffer.read(), **options))
    except SourceUnreadable as exc:
        _answer([str(exc)])
        return EXIT_REFUSED
    except (MemoryError, RecursionError):
        return EXIT_LIMIT
    except Exception as exc:  # noqa: BLE001 - il file e' rotto in un modo che la libreria non prevede
        # Solo il tipo: il messaggio puo' citare il contenuto del file.
        sys.stderr.write(type(exc).__name__)
        return _EXIT_BROKEN
    return 0


if __name__ == "__main__":  # pragma: no cover - parte in un processo a parte
    sys.exit(main())
