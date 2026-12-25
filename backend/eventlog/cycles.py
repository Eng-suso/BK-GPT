"""Il raccoglitore di cicli di Python, fermo mentre si calcola su un log.

Gli eventi e i disegni di prova sono milioni di oggetti che non formano cicli: lui li ripassa di continuo
senza liberare niente, ed era fino a meta' del tempo. La memoria che non serve piu' si libera lo stesso.
"""

from __future__ import annotations

import gc
import threading
from collections.abc import Iterator
from contextlib import contextmanager

_pauses = 0
_pause = threading.Lock()


@contextmanager
def without_cycle_collector() -> Iterator[None]:
    """Il raccoglitore di cicli fermo mentre si calcola su un log. Vale per tutto il processo:
    con piu' calcoli insieme riparte quando finisce l'ultimo.
    """
    global _pauses
    with _pause:
        if _pauses == 0 and not gc.isenabled():
            paused = False  # lo ha fermato qualcun altro: non tocca a noi riaccenderlo
        else:
            paused = True
            _pauses += 1
            gc.disable()
    try:
        yield
    finally:
        if paused:
            with _pause:
                _pauses -= 1
                if _pauses == 0:
                    gc.enable()
