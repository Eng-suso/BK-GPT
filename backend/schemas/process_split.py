"""Un processo grande diviso in piu' processi, dall'API (ADR-002, §4)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Name = Annotated[str, Field(max_length=120)]


class SplitProcess(BaseModel):
    """Un processo della suddivisione: come si chiama, chi lo guida e quali fasi comprende."""

    name: Name
    unit: Name = ""
    phase_ids: Annotated[list[str], Field(min_length=1, max_length=200)]


class SplitDecisionRequest(BaseModel):
    choice: Literal["separate", "single"]
    #: Una casella per fase, o tutti i passaggi su un foglio solo.
    detail: Literal["phases", "steps"] = "phases"
    #: Il piano che il consulente aveva davanti: se intanto e' cambiato, 409.
    plan_version: int
    #: Tutte le fasi, nel loro ordine; vuoto quando il processo resta uno.
    processes: Annotated[list[SplitProcess], Field(max_length=60)] = Field(default_factory=list)


class SplitPhase(BaseModel):
    id: str
    name: str
    unit: str
    steps: int


class DecidedProcess(SplitProcess):
    process_id: str
    #: La casella che lo rappresenta nella vista d'insieme.
    node_id: str
    #: I suoi passaggi, nel processo completo, sono cambiati: riconfermare la suddivisione ne crea uno nuovo.
    outdated: bool


class SplitDecision(BaseModel):
    choice: Literal["separate", "single"]
    detail: Literal["phases", "steps"]
    processes: list[DecidedProcess]
    #: Il processo completo e' cambiato dopo la scelta: i processi nati da li' no.
    outdated: bool


class ProcessSplitResponse(BaseModel):
    process_id: str
    name: str
    plan_version: int
    recommended: Literal["separate", "single"]
    phases: list[SplitPhase]
    proposal: list[SplitProcess]
    decision: SplitDecision | None
    overview_xml: str | None
