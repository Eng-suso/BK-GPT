"""I collegamenti fra processi, dall'API (ADR-002, F2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.text_input import LongText, ShortText

#: Un anno: oltre, e' quasi certamente un'unita' di misura sbagliata.
MAX_WAIT_MINUTES = 366 * 24 * 60


class ProcessHandoffResponse(BaseModel):
    from_process_id: str
    to_process_id: str
    state: Literal["suggested", "confirmed", "rejected"]
    #: Da dove viene: la suddivisione di un processo, un evento con lo stesso nome, il consulente.
    origin: Literal["split", "name", "consultant"]
    #: Il lavoro torna a un processo che viene prima: un respinto, una correzione.
    goes_back: bool
    #: Gli eventi su cui poggiava una conferma e che i disegni non hanno piu'.
    missing_events: list[str]


class DecideHandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["confirmed", "rejected"]


class HandoffContent(BaseModel):
    """Che cosa passa da un processo all'altro, come lo racconta chi ci lavora."""

    model_config = ConfigDict(extra="forbid")

    #: L'informazione o il documento che passa.
    what: LongText = Field(min_length=1)
    #: Con che mezzo: email, telefono, foglio condiviso, gestionale.
    channel: ShortText = ""
    #: Quanto aspetta di solito prima che qualcuno la prenda in carico; ``None`` = non si sa.
    wait_minutes: int | None = Field(default=None, ge=0, le=MAX_WAIT_MINUTES, strict=True)
    #: Quante volte su cento torna indietro perche' manca qualcosa; ``None`` = non si sa.
    incomplete_percent: int | None = Field(default=None, ge=0, le=100, strict=True)
    note: LongText = ""


class HandoffContentResponse(HandoffContent):
    from_process_id: str
    to_process_id: str
    updated_at: str
