"""Le ultime risposte costose, tenute per chi rifa' la stessa domanda."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable


class Recent[T]:
    """La chiave dice tutto cio' da cui una risposta dipende: se cambia, si rifa'.

    Con ``idle`` le risposte si lasciano andare dopo quei secondi senza domande.
    """

    def __init__(self, kept: int, *, idle: float | None = None) -> None:
        self._kept, self._idle = kept, idle
        self._found: OrderedDict[tuple[str | None, ...], T] = OrderedDict()
        self._lock = threading.Lock()
        self._leaving: threading.Timer | None = None

    def get(self, key: tuple[str | None, ...], make: Callable[[], T]) -> T:
        with self._lock:
            if key in self._found:
                self._found.move_to_end(key)
                self._wait_again()
                return self._found[key]
        # Fuori dal lucchetto: due richieste insieme rifanno il conto, ma nessuna aspetta quella di un altro.
        made = make()
        with self._lock:
            self._found[key] = made
            self._found.move_to_end(key)
            while len(self._found) > self._kept:
                self._found.popitem(last=False)
            self._wait_again()
        return made

    def clear(self) -> None:
        with self._lock:
            self._found.clear()

    def _wait_again(self) -> None:
        if self._idle is None:
            return
        if self._leaving is not None:
            self._leaving.cancel()
        self._leaving = threading.Timer(self._idle, self.clear)
        self._leaving.daemon = True
        self._leaving.start()
