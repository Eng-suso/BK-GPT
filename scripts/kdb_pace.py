"""Il passo comune delle corse dal vivo: tot richieste al minuto, contate fra tutti i processi.

Il credito di prova del fornitore concede poche richieste al minuto. Senza un
passo i 429 arrivano al prodotto e sembrano guasti suoi. Qui la richiesta aspetta
il suo turno prima di partire, e un 429 si riattende: nessuno dei due arriva a chi
si sta misurando. Il tempo speso ad aspettare si tiene a parte.

Sta da solo, senza import del progetto, perche' serve anche a `kdb_promoai.py`,
che gira in un altro ambiente.
"""

from __future__ import annotations

import fcntl
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

BUSY = 429
PATIENCE = 20


class Pace:
    """Un turno ogni `gap` secondi, tenuto in un file con lucchetto."""

    def __init__(self, file: Path, gap: float) -> None:
        self.file, self.gap, self.waited, self.refused = file, gap, 0.0, 0

    def turn(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a+", encoding="utf-8") as book:
            fcntl.flock(book, fcntl.LOCK_EX)
            book.seek(0)
            now = time.time()
            mine = max(now, float(book.read() or 0))
            book.truncate(0)
            book.write(str(mine + self.gap))
        self.waited += mine - now
        time.sleep(mine - now)


@contextmanager
def paced(host: str, file: Path, gap: float, session: Any = httpx.Client) -> Iterator[Pace]:
    """Ogni richiesta sincrona verso `host` aspetta il suo turno, per la durata del blocco.

    `session` e' la classe che spedisce: `httpx.Client`, o `requests.Session`
    per chi usa l'altra libreria. Hanno la stessa `send(richiesta, ...)`.
    """
    pace, send = Pace(file, gap), session.send

    def in_turn(client: Any, request: Any, **options: Any) -> Any:
        if urlsplit(str(request.url)).hostname != host:
            return send(client, request, **options)
        pace.turn()
        answer = send(client, request, **options)
        for _ in range(PATIENCE):
            if answer.status_code != BUSY:
                break
            answer.close()
            pace.refused += 1
            pace.turn()
            answer = send(client, request, **options)
        return answer

    session.send = in_turn
    try:
        yield pace
    finally:
        session.send = send
