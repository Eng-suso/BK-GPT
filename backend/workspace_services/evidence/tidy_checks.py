"""Un valore proposto dal modello regge sulle celle che cita? (ONB-8)

Il modello mette in ordine, non e' una fonte: ogni valore si confronta con le celle da cui dice di
averlo preso. Quello che non torna non si corregge e non si scarta: resta, con il motivo del dubbio,
e lo guarda il consulente.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from backend.memory.provenance import exact_span

ColumnKind = Literal["text", "date", "number"]
#: Perche' un valore va guardato. Le parole per il consulente stanno nel frontend e nel file scaricato.
Doubt = Literal["reworded", "number_missing", "not_a_number", "date_missing", "date_completed", "weekday_mismatch", "not_a_date"]

_MONTHS = (
    ("gen", "gennaio", "jan", "january"), ("feb", "febbraio", "february"), ("mar", "marzo", "march"),
    ("apr", "aprile", "april"), ("mag", "maggio", "may"), ("giu", "giugno", "jun", "june"),
    ("lug", "luglio", "jul", "july"), ("ago", "agosto", "aug", "august"),
    ("set", "sett", "settembre", "sep", "sept", "september"), ("ott", "ottobre", "oct", "october"),
    ("nov", "novembre", "november"), ("dic", "dicembre", "dec", "december"),
)
_MONTH_OF = {name: number for number, names in enumerate(_MONTHS, start=1) for name in names}
_WEEKDAYS = (
    r"lun(?:ed[iì])?|mon(?:day)?", r"mar(?:ted[iì])?|tue(?:s(?:day)?)?", r"mer(?:coled[iì])?|wed(?:nesday)?",
    r"gio(?:ved[iì])?|thu(?:rs(?:day)?)?", r"ven(?:erd[iì])?|fri(?:day)?", r"sab(?:ato)?|sat(?:urday)?",
    r"dom(?:enica)?|sun(?:day)?",
)
_WEEKDAY = re.compile(r"\b(?:" + "|".join(f"({names})" for names in _WEEKDAYS) + r")\.?,?\s+(\d{1,2})\b", re.IGNORECASE)
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})")
_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?(?!\d)")
_WORDED = re.compile(r"\b(\d{1,2})°?\s+([a-zà-ù]+)\.?(?:\s+(\d{4}))?", re.IGNORECASE)
_WORD = re.compile(r"[a-zà-ù]+", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
#: Una data nel testo non e' una quantita': il 4 di «4/3» non conferma «4 ore». «2.5» invece e' un numero.
_WRITTEN_DATE = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}|\b\d{1,2}([/.\-])\d{1,2}\1(?:\d{4}|\d{2})(?!\d)|\b\d{1,2}/\d{1,2}(?!\d)")
#: Il nome che la lettura da' a una colonna senza intestazione (`plaintext.py`): non l'ha scritto nessuno.
_UNNAMED_COLUMN = re.compile(r"(?:^|(?<=; ))colonna \d+: ", re.MULTILINE)
_CANONICAL_NUMBER = re.compile(r"-?\d{1,15}(?:\.\d{1,6})?")


@dataclass(frozen=True)
class Checked:
    value: str
    doubt: Doubt | None = None


def check(value: str, kind: ColumnKind, cells: Iterable[dict[str, Any]]) -> Checked:
    """Il valore nella sua forma unica, e il dubbio che lascia rispetto alle celle citate."""
    cells = list(cells)
    text = _UNNAMED_COLUMN.sub("", "\n".join(str(cell.get("text") or "") for cell in cells))
    if kind == "number":
        number = canonical_number(value)
        if number is None:
            return Checked(value, "not_a_number")
        return Checked(number, None if Decimal(number) in set(_numbers(_WRITTEN_DATE.sub(" ", text))) else "number_missing")
    if kind == "date":
        day = canonical_date(value)
        if day is None:
            return Checked(value, "not_a_date")
        sheets = " ".join(str((cell.get("locator") or {}).get("sheet") or "") for cell in cells)
        return Checked(day.isoformat(), _date_doubt(day, text, sheets))
    # Il testo come sta scritto nella cella, non come e' stato ricopiato.
    written = next((span for cell in cells if (span := _as_written(value, str(cell.get("text") or "")))), "")
    return Checked(written or value, None if written else "reworded")


def _as_written(value: str, text: str) -> str:
    """Il passaggio com'e' nella cella. A parole intere: «42» non e' dentro «1427»."""
    words = r"\s+".join(re.escape(word) for word in value.split())
    found = re.search(rf"(?<!\w){words}(?!\w)", text, re.IGNORECASE)
    return found.group() if found else exact_span(value, text)


def canonical_number(value: str) -> str | None:
    """``2.50`` diventa ``2.5``; quello che non e' un numero con il punto decimale, ``None``."""
    clean = value.strip()
    if not _CANONICAL_NUMBER.fullmatch(clean):
        return None
    try:
        number = Decimal(clean)
    except InvalidOperation:  # pragma: no cover - lo esclude gia' l'espressione
        return None
    return format(number.normalize() + 0, "f")


def canonical_date(value: str) -> dt.date | None:
    """Solo ``AAAA-MM-GG``, e solo un giorno che esiste."""
    clean = value.strip()
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", clean):
        return None
    try:
        return dt.date.fromisoformat(clean)
    except ValueError:
        return None


def _numbers(text: str) -> Iterator[Decimal]:
    """I numeri scritti nel testo. ``1.200`` si legge in due modi, e valgono entrambi."""
    for match in _NUMBER.finditer(text):
        written = match.group()
        marks = [char for char in written if char in ".,"]
        plain = written.replace(".", "").replace(",", "")
        if len(marks) == 1:
            yield Decimal(written.replace(",", "."))
        elif len(set(marks)) == 2:
            whole, decimals = written.rsplit(marks[-1], 1)
            yield Decimal(f"{whole.replace('.', '').replace(',', '')}.{decimals}")
        if all(len(group) == 3 for group in re.split(r"[.,]", written)[1:]):
            yield Decimal(plain)


def _date_doubt(day: dt.date, text: str, sheets: str) -> Doubt | None:
    for match in _WEEKDAY.finditer(text):
        said = next(index for index, name in enumerate(match.groups()[:-1]) if name)
        if int(match.groups()[-1]) == day.day and said != day.weekday():
            return "weekday_mismatch"
    dated = [(d, m, y) for d, m, y in _dates(text) if d == day.day and m == day.month]
    if any(year == day.year for _, _, year in dated):
        return None
    # Il mese e l'anno possono stare nel nome del foglio: «settembre 2026».
    around = f"{text} {sheets}"
    month = bool(dated) or any(_MONTH_OF.get(word.lower()) == day.month for word in _WORD.findall(around))
    # Il 7 e il 9 di una data gia' completa non sono giorni sparsi nel testo.
    loose = re.findall(r"(?<!\d)\d{1,2}(?!\d)", _ISO.sub(" ", text))
    if not dated and day.day not in {int(number) for number in loose}:
        return "date_missing"
    year = str(day.year) in _YEAR.findall(around)
    return None if month and year else "date_completed"


def _dates(text: str) -> Iterator[tuple[int, int, int | None]]:
    for year, month, day in _ISO.findall(text):
        yield int(day), int(month), int(year)
    # In «2026-09-07» la coda «09-07» sembra il 9 luglio: una data gia' letta non si rilegge.
    text = _ISO.sub(" ", text)
    for day, month, year in _NUMERIC.findall(text):
        yield int(day), int(month), (int(year) + (2000 if len(year) == 2 else 0)) if year else None
    for day, word, year in _WORDED.findall(text):
        if word.lower() in _MONTH_OF:
            yield int(day), _MONTH_OF[word.lower()], int(year) if year else None
