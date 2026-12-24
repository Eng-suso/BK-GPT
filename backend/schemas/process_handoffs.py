"""I collegamenti fra processi, dall'API (ADR-002, F2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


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
