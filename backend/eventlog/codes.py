"""Che cosa e' un codice, e quando due codici sono lo stesso. Una regola sola: fra tabelle, fra log e nei documenti."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

#: Meno codici in comune possono essere una coincidenza.
MIN_SHARED = 3
#: Quota dei valori di una colonna che devono sembrare codici.
CODE_SHARE = 0.8
_SAMPLE = 1000

_DATE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T].*)?")
_AMOUNT = re.compile(r"[-+]?[\d.,' ]*[.,]\d{1,3}")
#: «1», «27», «350»: quantita' e progressivi si ripetono in ogni file senza voler dire niente.
_SMALL_NUMBER = re.compile(r"[-+]?0*\d{1,4}")
#: Oltre, e' un testo.
LONGEST = 64


def same_code(value: str) -> str:
    """Lo stesso codice scritto in due modi: maiuscole, spazi e zeri davanti (Excel li toglie) non contano."""
    text = " ".join(value.split()).casefold()
    text = text.lstrip("0") or text[:1]
    return value if text == value else text


def looks_like_codes(values: Iterable[str]) -> bool:
    """Se quasi tutti i valori sono codici che da soli dicono di quale oggetto si parla."""
    return _mostly(values, _is_code)


def could_be_codes(values: Iterable[str]) -> bool:
    """Se i valori possono indicare un oggetto, anche con un nome o un progressivo: tutto tranne date, importi e testi."""
    return _mostly(values, lambda text: len(text) <= LONGEST and not _DATE.fullmatch(text) and not _AMOUNT.fullmatch(text))


def _mostly(values: Iterable[str], wanted: Callable[[str], bool]) -> bool:
    sample: list[str] = []
    for value in values:
        if text := value.strip():
            sample.append(text)
            if len(sample) == _SAMPLE:
                break
    return bool(sample) and sum(map(wanted, sample)) >= len(sample) * CODE_SHARE


def _is_code(text: str) -> bool:
    return (
        len(text) <= LONGEST and any(char.isdigit() for char in text)
        and not any(kind.fullmatch(text) for kind in (_DATE, _AMOUNT, _SMALL_NUMBER))
    )
