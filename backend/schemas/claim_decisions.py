"""Quale delle due versioni vale, deciso dal consulente dalla scheda della fonte (ONB-7)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Path
from pydantic import BaseModel, ConfigDict

from backend.schemas.text_input import LongText

#: Il numero di una riga, dentro quello che PostgreSQL sa contare: oltre, 422 e non un guasto.
RowId = Annotated[int, Path(ge=1, le=2**31 - 1)]
#: ``claim``: vale questa fonte. ``other``: vale l'altra. ``both``: valgono entrambe, in casi diversi.
Holds = Literal["claim", "other", "both"]


class DecideRelationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holds: Holds
    note: LongText = ""


class RelationDecisionResponse(BaseModel):
    holds: Holds
    note: str
    decided_at: str
