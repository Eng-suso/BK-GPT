"""Come il file scrive date e numeri: lo dice il consulente, uguale per ogni tabella e ogni mapping."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

AttributeType = Literal["number", "text", "category", "date"]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimestampFormat(Spec):
    """``pattern`` alla strftime (es. ``%d/%m/%Y %H:%M``); vuoto = ISO 8601.

    I timestamp senza fuso si leggono in ``timezone``; quelli con il fuso lo tengono.
    """

    pattern: str | None = None
    timezone: str = "Europe/Rome"

    @model_validator(mode="after")
    def _known_zone(self):
        known_zone(self.timezone)
        return self


def known_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"fuso orario sconosciuto: {name}") from exc


class NumberFormat(Spec):
    decimal: Literal[".", ","] = "."
    thousands: Literal["", ".", ",", " ", "'"] = ""

    @model_validator(mode="after")
    def _distinct(self):
        if self.decimal == self.thousands:
            raise ValueError("separatore decimale e delle migliaia devono essere diversi")
        return self


class AttributeColumn(Spec):
    column: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=64)
    type: AttributeType = "text"


def parse_time(raw: str, pattern: str | None, zone: ZoneInfo) -> datetime | None:
    try:
        moment = datetime.strptime(raw, pattern) if pattern else datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=zone)


#: Anche con l'esponente: Excel e molti gestionali scrivono 28 milioni «2.8E7».
_NUMBER = re.compile(r"^[+-]?\d+(\.\d+)?([eE][+-]?\d{1,2})?$")


def parse_number(raw: str, numbers: NumberFormat) -> float | None:
    """Il numero scritto nel formato del file, o ``None`` se non e' un numero."""
    text = raw.replace(" ", " ").strip()
    if numbers.thousands and numbers.thousands in text and "e" in text.casefold():
        return None  # con l'esponente le migliaia non si separano: «2.8E7» qui diventerebbe 280 milioni
    if numbers.thousands:
        text = text.replace(numbers.thousands, "")
    if numbers.decimal == ",":
        text = text.replace(",", ".")
    text = text.replace(" ", "")
    return float(text) if _NUMBER.match(text) else None
