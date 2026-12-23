"""I limiti di ritmo come dipendenze di rotta (i numeri stanno in `backend/rate_limits.py`)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable

from fastapi import Depends

from backend.rate_limits import RateLimit, Slots, enabled
from backend.security import AuthPrincipal, require_principal


def limited(rate: RateLimit, slots: Slots | None = None) -> Callable[..., AsyncIterator[None]]:
    """La dipendenza di una rotta che costa: il suo ritmo e, se serve, i suoi posti.

    Il posto si libera quando la risposta e' finita, anche se era in streaming o
    se il client se n'e' andato.
    """

    async def dependency(principal: AuthPrincipal = Depends(require_principal)) -> AsyncIterator[None]:
        if not enabled():
            yield
            return
        rate.check(principal.tenant_id)
        if slots is None:
            yield
            return
        await slots.enter(principal.tenant_id)
        try:
            yield
        finally:
            slots.leave(principal.tenant_id)

    return dependency
