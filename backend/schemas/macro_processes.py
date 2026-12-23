"""I macroprocessi di un'azienda, dall'API (ADR-002, F1)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

Name = Annotated[str, Field(max_length=120)]


class _MacroProcessFields(BaseModel):
    owner: Name = ""
    #: Il codice in un catalogo di riferimento, per esempio APQC.
    framework_code: Annotated[str, Field(max_length=40)] | None = None
    #: Il macroprocesso che lo contiene; ``None`` = primo livello.
    parent_id: str | None = None
    #: Il posto fra i macroprocessi con lo stesso padre, da zero; ``None`` = resta dov'e'.
    position: Annotated[int, Field(ge=0, le=10_000)] | None = None
    #: I processi che contiene, nel loro ordine; ``None`` = restano quelli che ci sono.
    process_ids: Annotated[list[str], Field(max_length=500)] | None = None


class CreateMacroProcessRequest(_MacroProcessFields):
    name: Name


class UpdateMacroProcessRequest(_MacroProcessFields):
    # Patch parziale: un campo non dichiarato resta com'e'.
    name: Name = ""
    #: L'elenco da cui e' partito chi manda ``process_ids``: se intanto e' cambiato, 409.
    previous_process_ids: list[str] | None = None


class MacroProcessResponse(BaseModel):
    id: str
    client_id: str
    parent_id: str | None
    #: Quanti macroprocessi lo contengono, uno dentro l'altro.
    level: int
    name: str
    owner: str
    framework_code: str | None
    #: I processi attivi, nel loro ordine.
    process_ids: list[str]
