"""I limiti di ritmo come dipendenze di rotta (i numeri stanno in `backend/rate_limits.py`)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable

from fastapi import Depends

from backend.rate_limits import RateLimit, Slots, current_place, enabled
from backend.security import AuthPrincipal, require_principal


def limited(rate: RateLimit, slots: Slots | None = None) -> Callable[..., AsyncIterator[None]]:
    """La dipendenza di una rotta che costa: il suo ritmo e, se serve, i suoi posti.

    Il posto si libera quando la risposta e' finita, anche in streaming, e quando
    ha finito il lavoro che ha avviato (`Place`).
    """

    async def dependency(principal: AuthPrincipal = Depends(require_principal)) -> AsyncIterator[None]:
        if not enabled():
            yield
            return
        rate.check(principal.tenant_id)
        if slots is None:
            yield
            return
        place = await slots.enter(principal.tenant_id)
        current_place.set(place)
        try:
            yield
        finally:
            place.release()

    return dependency
