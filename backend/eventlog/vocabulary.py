"""Le parole di un settore, fuori dal motore: servono solo a proporre una prima scelta, che il consulente cambia.

Stanno in ``vocabulary.json``: per un altro settore si cambia il file, non il codice. Senza parole il motore
funziona lo stesso e non propone niente.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

FILE = Path(__file__).with_name("vocabulary.json")


class _Words(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Le parole di ogni documento, nell'ordine in cui i documenti si seguono.
    documents: tuple[tuple[str, ...], ...]
    # Un passo che annulla il documento.
    cancels: tuple[str, ...]
    # Un passo che parla del documento senza registrarne uno.
    not_a_document: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Vocabulary:
    documents: tuple[re.Pattern[str], ...]
    cancels: re.Pattern[str]
    not_a_document: re.Pattern[str]


@cache
def vocabulary(file: Path = FILE) -> Vocabulary:
    words = _Words.model_validate_json(file.read_text(encoding="utf-8"))
    return Vocabulary(tuple(map(_begins, words.documents)), _begins(words.cancels), _begins(words.not_a_document))


def _begins(words: tuple[str, ...]) -> re.Pattern[str]:
    """Una parola che comincia cosi': «paga» non e' in «propaga». Senza parole non riconosce niente."""
    return re.compile(rf"\b(?:{'|'.join(map(re.escape, words))})" if words else r"(?!)", re.IGNORECASE)
