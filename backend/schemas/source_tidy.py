"""La tabella ordinata di un foglio: che cosa si legge e che cosa il consulente puo' cambiare (ONB-8)."""

from __future__ import annotations

import unicodedata
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.schemas.text_input import ShortText
from backend.workspace_services.evidence.tidy_checks import ColumnKind, Doubt

#: Quanto tiene una cella di Excel: il valore viene da li' e ci deve poter tornare.
CELL_MAX = 32_767
#: 12 colonne lette dal foglio, e il colore.
MAX_VALUES = 13


def _titled(value: str) -> str:
    if not value:
        raise ValueError("Il titolo della colonna è obbligatorio.")
    return value


def _all_different(titles: list[str]) -> list[str]:
    if len({title.casefold() for title in titles}) != len(titles):
        raise ValueError("Due colonne hanno lo stesso titolo.")
    return titles


def _printable(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in "\n\t" for char in value):
        raise ValueError("Il testo contiene caratteri non ammessi.")
    return value


ColumnTitle = Annotated[ShortText, StringConstraints(max_length=80), AfterValidator(_titled)]
CellValue = Annotated[str, StringConstraints(max_length=CELL_MAX, strip_whitespace=True), AfterValidator(_printable)]
ColumnKey = Annotated[str, StringConstraints(pattern=r"^(c\d{1,2}|color)$")]


class RequestTidyRequest(BaseModel):
    """Le colonne volute; vuoto, le propone DeliR leggendo il foglio."""

    model_config = ConfigDict(extra="forbid")

    titles: Annotated[list[ColumnTitle], Field(max_length=12), AfterValidator(_all_different)] = Field(default_factory=list)


class TidyColumnModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ColumnKey
    title: ColumnTitle


class RenameTidyColumnsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[TidyColumnModel] = Field(min_length=1, max_length=MAX_VALUES)

    @model_validator(mode="after")
    def _distinct(self) -> RenameTidyColumnsRequest:
        _all_different([column.title for column in self.columns])
        if len({column.key for column in self.columns}) != len(self.columns):
            raise ValueError("Una colonna compare due volte.")
        return self


class TidyValuesRequest(BaseModel):
    """I valori di una riga, per colonna: quelli che non ci sono restano come sono."""

    model_config = ConfigDict(extra="forbid")

    values: dict[ColumnKey, CellValue] = Field(max_length=MAX_VALUES)


class TidyRemovedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    removed: bool


class ConfirmTidyRequest(BaseModel):
    """I valori con questo motivo vanno bene cosi'. Quelli di una riga sola si confermano salvandola."""

    model_config = ConfigDict(extra="forbid")

    doubt: Doubt


class TidyColumnResponse(BaseModel):
    key: str
    title: str
    kind: ColumnKind


class TidyResponse(BaseModel):
    """Lo stato della tabella; `none` quando il foglio non e' mai stato riordinato."""

    #: Il file ha righe e colonne: si puo' riordinare.
    available: bool
    status: Literal["none", "pending", "done", "failed"]
    #: In coda ma ferma: l'account ha usato la sua quota del giorno.
    paused: bool = False
    error: str | None = None
    titles: list[str] = Field(default_factory=list)
    columns: list[TidyColumnResponse] = Field(default_factory=list)
    rows: int = 0
    removed: int = 0
    to_check: int = 0
    #: Quanti valori da verificare per ogni motivo.
    doubts: dict[Doubt, int] = Field(default_factory=dict)
    edited: int = 0
    unplaced: int = 0
    left_out: int = 0
    updated_at: str | None = None


class TidyOriginResponse(BaseModel):
    ref: str
    text: str


class TidyRowResponse(BaseModel):
    id: int
    #: Il numero della riga nella tabella, da 1, senza contare quelle tolte.
    number: int
    values: dict[str, str]
    #: Le celle da cui viene ogni valore, con il loro testo.
    origins: dict[str, list[TidyOriginResponse]]
    doubts: dict[str, Doubt]
    removed: bool
    edited: bool


class TidyRowsResponse(BaseModel):
    total: int
    rows: list[TidyRowResponse]


class TidyUnplacedResponse(BaseModel):
    total: int
    cells: list[TidyOriginResponse]
